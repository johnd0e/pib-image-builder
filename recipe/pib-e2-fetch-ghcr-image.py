#!/usr/bin/env python3
"""Fetch a GHCR image over IPv4 into a verified OCI stream for docker load."""

import hashlib
import http.client
import json
import os
import re
import socket
import subprocess
import sys
import tarfile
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


def fetch_blob(base, descriptor, headers, cache, partial_path=None):
    digest = checked_digest(descriptor["digest"])
    size = descriptor["size"]
    if not isinstance(size, int) or size <= 0:
        raise ValueError("invalid blob size")
    path = cache / digest.split(":")[1]
    if path.exists() and path.stat().st_size == size and file_digest(path) == digest:
        print(f"OCI_BLOB_CACHE_HIT digest={digest} transferred_bytes=0", file=sys.stderr, flush=True)
        return path
    print(f"OCI_BLOB_CACHE_MISS digest={digest}", file=sys.stderr, flush=True)
    transferred = 0
    if path.exists() and path.stat().st_size >= size:
        path.unlink()
    partial = partial_path or path.with_suffix(".partial")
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


def main():
    if len(sys.argv) != 3:
        raise SystemExit("Usage: pib-e2-fetch-ghcr-image.py ghcr.io/OWNER/IMAGE:TAG CACHE_DIR")
    reference = sys.argv[1]
    match = re.fullmatch(r"ghcr\.io/([a-z0-9._/-]+):([A-Za-z0-9_][A-Za-z0-9_.-]*)", reference)
    if not match:
        raise SystemExit("only tagged ghcr.io references are supported")
    repository, tag = match.groups()
    cache = Path(sys.argv[2])
    cache.mkdir(parents=True, exist_ok=True)
    # Restrict DNS resolution for this process only. Docker's daemon remains unchanged.
    original_getaddrinfo = socket.getaddrinfo

    def ipv4_only(host, port, family=0, type=0, proto=0, flags=0):
        return original_getaddrinfo(host, port, socket.AF_INET, type, proto, flags)

    socket.getaddrinfo = ipv4_only
    token_url = "https://ghcr.io/token?" + urllib.parse.urlencode({
        "service": "ghcr.io", "scope": f"repository:{repository}:pull",
    })
    def authenticated_headers():
        with open_url(token_url) as response:
            token = json.load(response)["token"]
        return {"Authorization": f"Bearer {token}", "Accept": ACCEPT}

    headers = authenticated_headers()
    base = f"https://ghcr.io/v2/{repository}"

    def manifest(name, expected=None):
        with open_url(f"{base}/manifests/{name}", headers) as response:
            data = response.read(8 * 1024 * 1024 + 1)
        if len(data) > 8 * 1024 * 1024 or (expected and digest_bytes(data) != expected):
            raise ValueError("manifest size or digest invalid")
        return data, json.loads(data)

    index_bytes, index = manifest(tag)
    registry_digest = digest_bytes(index_bytes)
    if "manifests" in index:
        choices = [item for item in index["manifests"]
                   if item.get("platform", {}).get("os") == "linux"
                   and item.get("platform", {}).get("architecture") == "arm64"]
        if len(choices) != 1:
            raise ValueError("expected exactly one linux/arm64 manifest")
        descriptor = choices[0]
        manifest_bytes, image = manifest(checked_digest(descriptor["digest"]), descriptor["digest"])
    else:
        manifest_bytes, image = index_bytes, index
    config = image["config"]
    blobs = [config, *image["layers"]]
    shared_root = os.environ.get("PIB_E2_CACHE_ROOT")
    paths = []
    for item in blobs:
        digest = checked_digest(item["digest"])
        if shared_root:
            shared = Cache(shared_root)
            key = digest.split(":")[1]
            # Materialize a run-local link while holding the same lock used by pruning.
            with shared.lock(key):
                path = fetch_blob(base, item, authenticated_headers, shared.objects, shared.partial / key)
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
        else:
            local = fetch_blob(base, item, authenticated_headers, cache)
        paths.append((digest, local))
    configuration = json.loads(paths[0][1].read_bytes())
    if (configuration.get("os"), configuration.get("architecture")) != ("linux", "arm64"):
        raise ValueError("image config is not linux/arm64")
    image_digest = digest_bytes(manifest_bytes)
    descriptor = {
        "mediaType": image["mediaType"], "digest": image_digest, "size": len(manifest_bytes),
        "annotations": {"org.opencontainers.image.ref.name": reference, "io.containerd.image.name": reference},
    }
    # Docker's OCI importer consumes an OCI layout. Stream it to avoid a second large archive.
    process = subprocess.Popen(["docker", "load"], stdin=subprocess.PIPE, stdout=sys.stderr, stderr=sys.stderr)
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
        if process.wait() != 0:
            raise RuntimeError("docker load failed")
    except BaseException:
        process.kill()
        process.wait()
        raise
    for _, path in paths:
        path.unlink(missing_ok=True)
    try:
        cache.rmdir()
    except OSError:
        pass
    print(registry_digest)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"OCI_FETCH_FAILED type={type(error).__name__}", file=sys.stderr)
        sys.exit(1)
