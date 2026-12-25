#!/usr/bin/env python3
"""Fetch a GHCR image into a verified OCI stream for docker load."""

import hashlib
import http.client
import json
import os
import re
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pib_download_cache import Cache

ACCEPT = ", ".join((
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json",
))
DIGEST = re.compile(r"sha256:[0-9a-f]{64}\Z")
TARGET_ARCHITECTURE = "arm64"


class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).scheme != "https":
            raise ValueError("registry redirected to a non-HTTPS URL")
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected and urllib.parse.urlsplit(req.full_url).netloc != urllib.parse.urlsplit(newurl).netloc:
            redirected.remove_header("Authorization")
        return redirected


opener = urllib.request.build_opener(SafeRedirect())


def open_url(url, headers=None):
    return opener.open(urllib.request.Request(url, headers=headers or {}), timeout=90)


def read_metadata(url, headers=None, limit=8 * 1024 * 1024):
    # Retry transient registry failures without logging URLs or credentials.
    for attempt in range(1, 5):
        try:
            with open_url(url, headers) as response:
                data = response.read(limit + 1)
            if len(data) > limit:
                raise ValueError("registry metadata exceeds size limit")
            return data
        except urllib.error.HTTPError as error:
            if error.code not in (408, 429, 500, 502, 503, 504) or attempt == 4:
                raise
            status = str(error.code)
        except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException) as error:
            if attempt == 4:
                raise
            status = type(error).__name__
        print(f"OCI_METADATA_RETRY attempt={attempt} error={status}", file=sys.stderr, flush=True)
        time.sleep(2 ** attempt)
    raise RuntimeError("unreachable")


def digest_bytes(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def checked_digest(value):
    if not isinstance(value, str) or not DIGEST.fullmatch(value):
        raise ValueError("invalid SHA-256 descriptor")
    return value


def file_digest(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return "sha256:" + digest.hexdigest()


def object_stamp(path):
    """Return identity and change metadata without following symlinks."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(f"unsafe OCI cache entry: {path}")
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def shared_hit_stamp(shared, key, size):
    path = shared.objects / key
    stamp = object_stamp(path)
    if not stamp or stamp[2] != size:
        return None
    metadata = shared.metadata / (key + ".json")
    if object_stamp(metadata) is None:
        return None
    try:
        record = json.loads(metadata.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return None
    return stamp if isinstance(record, dict) and record.get("sha256") == key and record.get("size") == size else None


def invalidate_cached_hits(hits, diagnostics):
    """Remove only unchanged objects used by the rejected import."""
    identified = {value.split(":")[1] for value in diagnostics}
    selected = [hit for hit in hits if hit[1] in identified] or hits
    for shared, key, stamp in selected:
        with shared.lock(key):
            path = shared.objects / key
            if object_stamp(path) != stamp:
                print(f"OCI_CACHE_INVALIDATION_SKIPPED sha256={key} reason=changed", file=sys.stderr)
                continue
            path.unlink()
            (shared.metadata / (key + ".json")).unlink(missing_ok=True)
            print(f"OCI_CACHE_INVALIDATED sha256={key}", file=sys.stderr)


def fetch_blob(base, descriptor, headers, cache, partial_path=None, verified_hit=False):
    digest = checked_digest(descriptor["digest"])
    size = descriptor["size"]
    if not isinstance(size, int) or size <= 0:
        raise ValueError("invalid blob size")
    path = cache / digest.split(":")[1]
    stamp = object_stamp(path)
    partial = partial_path or path.with_suffix(".partial")
    object_stamp(partial)
    if stamp and stamp[2] == size and (verified_hit or file_digest(path) == digest):
        print(f"OCI_BLOB_CACHE_HIT digest={digest} transferred_bytes=0", file=sys.stderr, flush=True)
        return path
    print(f"OCI_BLOB_CACHE_MISS digest={digest}", file=sys.stderr, flush=True)
    transferred = 0
    if path.exists() and path.stat().st_size >= size:
        path.unlink()
    for attempt in range(1, 7):
        try:
            offset = partial.stat().st_size if partial.exists() else 0
            if offset >= size:
                if offset == size and file_digest(partial) == digest:
                    partial.replace(path)
                    return path
                partial.unlink()
                offset = 0
            request_headers = dict(headers())
            if offset:
                request_headers["Range"] = f"bytes={offset}-"
            with open_url(f"{base}/blobs/{digest}", request_headers) as response:
                if response.status == 206:
                    if not response.headers.get("Content-Range", "").startswith(f"bytes {offset}-"):
                        raise ValueError("unexpected blob range")
                elif response.status == 200:
                    offset = 0
                else:
                    raise ValueError("unexpected blob response")
                with partial.open("ab" if offset else "wb") as stream:
                    while chunk := response.read(1024 * 1024):
                        stream.write(chunk)
                        transferred += len(chunk)
                        if stream.tell() > size:
                            raise ValueError("blob exceeds declared size")
            if partial.stat().st_size != size:
                raise OSError("incomplete blob")
            if file_digest(partial) != digest:
                partial.unlink(missing_ok=True)
                raise ValueError("blob SHA-256 mismatch")
            partial.replace(path)
            print(f"OCI_BLOB_VERIFIED digest={digest} bytes={size} transferred_bytes={transferred}", file=sys.stderr, flush=True)
            return path
        except (OSError, ValueError, http.client.HTTPException, urllib.error.URLError) as error:
            print(f"OCI_BLOB_RETRY digest={digest} attempt={attempt} error={type(error).__name__}", file=sys.stderr, flush=True)
            if attempt == 6:
                raise
            time.sleep(min(60, 2 ** attempt))
    raise RuntimeError("unreachable")


def add_bytes(archive, name, data):
    import io
    info = tarfile.TarInfo(name)
    info.size = len(data)
    archive.addfile(info, io.BytesIO(data))


# Docker can report unpack failures while returning zero and printing a loaded tag.
LOAD_ERROR = re.compile(
    rb"error unpacking image|failed to (?:extract|unpack)|"
    rb"content digest [^\r\n]{0,512}(?:not found|mismatch)|"
    rb"unexpected (?:commit )?digest|error response from daemon", re.IGNORECASE
)


def inspect_docker_load_output(output, diagnostics=None):
    """Forward diagnostics and detect errors across chunk boundaries."""
    tail = b""
    rejected = False
    while True:
        chunk = output.read(65536)
        if not chunk:
            break
        combined = tail + chunk
        rejected |= bool(LOAD_ERROR.search(combined))
        if diagnostics is not None:
            diagnostics.update(value.decode("ascii") for value in
                               re.findall(rb"sha256:[0-9a-f]{64}", combined))
        tail = combined[-1024:]
        sys.stderr.write(chunk.decode("utf-8", errors="replace"))
    sys.stderr.flush()
    return rejected


def finish_staged_image(staging, reference, promote):
    try:
        if promote:
            subprocess.run(["docker", "tag", staging, reference], check=True,
                           stdout=sys.stderr, stderr=sys.stderr)
    finally:
        # Only the unique tag created for this attempt may be removed.
        subprocess.run(["docker", "image", "rm", staging], check=False,
                       stdout=sys.stderr, stderr=sys.stderr)


def main():
    if len(sys.argv) != 3:
        raise SystemExit("Usage: pib-fetch-ghcr-image.py ghcr.io/OWNER/IMAGE:TAG CACHE_DIR")
    reference = sys.argv[1]
    match = re.fullmatch(r"ghcr\.io/([a-z0-9._/-]+):([A-Za-z0-9_][A-Za-z0-9_.-]*)", reference)
    if not match:
        raise SystemExit("only tagged ghcr.io references are supported")
    repository, tag = match.groups()
    cache = Path(sys.argv[2])
    cache.mkdir(parents=True, exist_ok=True)
    token_url = "https://ghcr.io/token?" + urllib.parse.urlencode({
        "service": "ghcr.io", "scope": f"repository:{repository}:pull",
    })
    def authenticated_headers():
        token = json.loads(read_metadata(token_url))["token"]
        return {"Authorization": f"Bearer {token}", "Accept": ACCEPT}

    headers = authenticated_headers()
    base = f"https://ghcr.io/v2/{repository}"

    def manifest(name, expected=None):
        data = read_metadata(f"{base}/manifests/{name}", headers)
        if len(data) > 8 * 1024 * 1024 or (expected and digest_bytes(data) != expected):
            raise ValueError("manifest size or digest invalid")
        return data, json.loads(data)

    index_bytes, index = manifest(tag)
    registry_digest = digest_bytes(index_bytes)
    if "manifests" in index:
        choices = [item for item in index["manifests"]
                   if item.get("platform", {}).get("os") == "linux"
                   and item.get("platform", {}).get("architecture") == TARGET_ARCHITECTURE]
        if len(choices) != 1:
            raise ValueError(f"expected exactly one linux/{TARGET_ARCHITECTURE} manifest")
        descriptor = choices[0]
        manifest_bytes, image = manifest(checked_digest(descriptor["digest"]), descriptor["digest"])
    else:
        manifest_bytes, image = index_bytes, index
    config = image["config"]
    blobs = [config, *image["layers"]]
    shared_root = os.environ.get("PIB_IMAGE_CACHE_ROOT")
    paths = []
    hits = []
    linked_paths = []
    try:
        for item in blobs:
            digest = checked_digest(item["digest"])
            if shared_root:
                shared = Cache(shared_root)
                key = digest.split(":")[1]
                # Materialize a run-local link while holding the same lock used by pruning.
                with shared.lock(key):
                    stamp = shared_hit_stamp(shared, key, item["size"])
                    path = fetch_blob(base, item, authenticated_headers, shared.objects, shared.partial / key,
                                      verified_hit=stamp is not None)
                    shared.record(key, base, path.stat().st_size)
                    local = cache / key
                    if local.exists():
                        local.unlink()
                    try:
                        os.link(path, local)
                    except OSError as error:
                        import errno
                        import shutil
                        if error.errno != errno.EXDEV:
                            raise
                        shutil.copyfile(path, local)
                    linked_paths.append(local)
                    if stamp is not None:
                        hits.append((shared, key, object_stamp(path)))
            else:
                local = fetch_blob(base, item, authenticated_headers, cache)
            paths.append((digest, local))
        try:
            configuration = json.loads(paths[0][1].read_bytes())
            if (configuration.get("os"), configuration.get("architecture")) != ("linux", TARGET_ARCHITECTURE):
                raise ValueError(f"image config is not linux/{TARGET_ARCHITECTURE}")
        except (ValueError, AttributeError):
            config_hits = [hit for hit in hits if hit[1] == paths[0][0].split(":")[1]]
            invalidate_cached_hits(config_hits, {paths[0][0]})
            raise
        image_digest = digest_bytes(manifest_bytes)
        descriptor = {
            "mediaType": image["mediaType"], "digest": image_digest, "size": len(manifest_bytes),
            "annotations": {"org.opencontainers.image.ref.name": reference, "io.containerd.image.name": reference},
        }
        # Load under an attempt-owned tag. The selected tag changes only after
        # Docker's exit status and diagnostics have both passed.
        import uuid
        staging = reference.rsplit(":", 1)[0] + ":pib-image-stage-" + uuid.uuid4().hex
        descriptor["annotations"] = {"org.opencontainers.image.ref.name": staging, "io.containerd.image.name": staging}
        approved = False
        try:
            with tempfile.TemporaryFile() as output:
                process = subprocess.Popen(["docker", "load"], stdin=subprocess.PIPE,
                                           stdout=output, stderr=subprocess.STDOUT)
                try:
                    assert process.stdin is not None
                    with tarfile.open(fileobj=process.stdin, mode="w|") as archive:
                        add_bytes(archive, "oci-layout", b'{"imageLayoutVersion":"1.0.0"}')
                        add_bytes(archive, "index.json", json.dumps({
                            "schemaVersion": 2, "manifests": [descriptor],
                        }).encode())
                        add_bytes(archive, "blobs/sha256/" + image_digest.split(":")[1], manifest_bytes)
                        for digest, path in paths:
                            archive.add(path, arcname="blobs/sha256/" + digest.split(":")[1], recursive=False)
                    process.stdin.close()
                    code = process.wait()
                except BaseException:
                    process.kill()
                    process.wait()
                    output.seek(0)
                    diagnostics = set()
                    if inspect_docker_load_output(output, diagnostics):
                        invalidate_cached_hits(hits, diagnostics)
                    raise
                output.seek(0)
                diagnostics = set()
                rejected = inspect_docker_load_output(output, diagnostics)
                if code != 0 or rejected:
                    invalidate_cached_hits(hits, diagnostics)
                    raise RuntimeError(f"docker load rejected: exit={code} diagnostic={rejected}")
            finish_staged_image(staging, reference, True)
            approved = True
        finally:
            if not approved:
                finish_staged_image(staging, reference, False)
        for _, path in paths:
            path.unlink(missing_ok=True)
        try:
            cache.rmdir()
        except OSError:
            pass
    finally:
        for local in linked_paths:
            local.unlink(missing_ok=True)
    print(registry_digest)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"OCI_FETCH_FAILED type={type(error).__name__}", file=sys.stderr)
        sys.exit(1)
