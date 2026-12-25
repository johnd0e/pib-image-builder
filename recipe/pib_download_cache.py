#!/usr/bin/env python3
"""Verified, host-wide download cache. Linux only; run as the build account."""
import argparse
import contextlib
import hashlib
import json
import lzma
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

SHA = re.compile(r"[0-9a-f]{64}\Z")
CHUNK = 1024 * 1024


def digest(path):
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(CHUNK), b""):
            value.update(chunk)
    return value.hexdigest()


def safe_directory(path, create=True):
    path = Path(path).absolute()
    for part in reversed((path, *path.parents)):
        if part.is_symlink():
            raise ValueError(f"symlink directory: {part}")
        if not part.exists() and not create:
            continue
        if create:
            part.mkdir(exist_ok=True)
        if not part.is_dir():
            raise ValueError(f"not a directory: {part}")
    return path


def available_bytes(path):
    info = os.statvfs(path)
    return info.f_bavail * info.f_frsize


def regular(path):
    try:
        return stat.S_ISREG(path.lstat().st_mode)
    except FileNotFoundError:
        return False


def atomic_json(path, value):
    fd, temporary = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, sort_keys=True)
            stream.write("\n")
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


class Cache:
    def __init__(self, root, create=True):
        self.root = safe_directory(root, create)
        self.objects = safe_directory(self.root / "objects" / "sha256", create)
        self.metadata = safe_directory(self.root / "metadata", create)
        self.locks = safe_directory(self.root / "locks", create)
        self.partial = safe_directory(self.root / "partial", create)
        self.trees = safe_directory(self.root / "trees", create)
        self.tree_metadata = safe_directory(self.root / "tree-metadata", create)
        self.aliases = safe_directory(self.root / "aliases", create)

    @contextlib.contextmanager
    def lock(self, key, nonblocking=False, existing=False):
        import fcntl
        if not SHA.fullmatch(key):
            raise ValueError("invalid SHA-256")
        flags = os.O_RDWR | os.O_NOFOLLOW | (0 if existing else os.O_CREAT)
        fd = os.open(self.locks / key, flags, 0o600)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise ValueError("invalid lock")
            fcntl.flock(fd, fcntl.LOCK_EX | (fcntl.LOCK_NB if nonblocking else 0))
            yield
        finally:
            os.close(fd)

    def record(self, key, source, size):
        path = self.metadata / (key + ".json")
        created = time.time()
        if regular(path):
            try:
                previous = json.loads(path.read_text(encoding="utf-8"))
                created = previous["created_at"]
                if source == "verified-local":
                    source = previous.get("source", source)
            except (ValueError, KeyError, TypeError):
                pass
        atomic_json(path, {"sha256": key, "source": source, "size": size,
                           "created_at": created, "last_used_at": time.time()})

    def _copy(self, source, destination):
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(dir=destination.parent)
        try:
            with os.fdopen(fd, "wb") as output, source.open("rb") as stream:
                shutil.copyfileobj(stream, output, CHUNK)
            os.replace(temporary, destination)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def _copy_verified(self, source, destination, key, size=None):
        """Publish a private copy only after verifying the bytes written."""
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        temporary = None
        try:
            with os.fdopen(fd, "rb") as stream:
                info = os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode):
                    raise ValueError(f"unsafe cache entry: {source}")
                if size is not None and info.st_size != size:
                    return False
                out_fd, temporary = tempfile.mkstemp(dir=destination.parent)
                observed, count = hashlib.sha256(), 0
                with os.fdopen(out_fd, "wb") as output:
                    for chunk in iter(lambda: stream.read(CHUNK), b""):
                        count += len(chunk)
                        if size is not None and count > size:
                            return False
                        observed.update(chunk)
                        output.write(chunk)
                if observed.hexdigest() != key or (size is not None and count != size):
                    return False
                os.replace(temporary, destination)
                temporary = None
                return True
        finally:
            if temporary is not None:
                os.unlink(temporary)

    def get(self, key, destination, size=None):
        with self.lock(key):
            obj = self.objects / key
            if obj.is_symlink() or (obj.exists() and not regular(obj)):
                raise ValueError(f"unsafe cache entry: {obj}")
            if not obj.exists():
                return False
            if not self._copy_verified(obj, destination, key, size):
                print(f"CACHE_VERIFY_FAILURE sha256={key}")
                return False
            self.record(key, "verified-local", obj.stat().st_size)
            return True

    def put(self, key, source, size=None, provenance="local"):
        source = Path(source)
        if not regular(source) or digest(source) != key or (size is not None and source.stat().st_size != size):
            raise ValueError("source size or SHA-256 mismatch")
        with self.lock(key):
            obj = self.objects / key
            if obj.is_symlink() or (obj.exists() and not regular(obj)):
                raise ValueError(f"unsafe cache entry: {obj}")
            if not obj.exists() or digest(obj) != key:
                self._copy(source, obj)
                if digest(obj) != key:
                    obj.unlink()
                    raise ValueError("source changed during cache import")
            self.record(key, provenance, obj.stat().st_size)

    def alias_put(self, identity, key):
        if not SHA.fullmatch(identity) or not SHA.fullmatch(key):
            raise ValueError("invalid alias identity")
        with self.lock(key):
            obj = self.objects / key
            if not regular(obj) or digest(obj) != key:
                raise ValueError("alias object is missing or invalid")
            atomic_json(self.aliases / (identity + ".json"),
                        {"sha256": key, "verified_image_sha256": identity, "recorded_at": time.time()})

    def alias_get(self, identity, destination):
        if not SHA.fullmatch(identity):
            raise ValueError("invalid alias identity")
        path = self.aliases / (identity + ".json")
        if not regular(path):
            return False
        info = json.loads(path.read_text(encoding="utf-8"))
        key = info.get("sha256", "")
        return bool(SHA.fullmatch(key) and info.get("verified_image_sha256") == identity
                    and self.get(key, destination))

    def base_os_hit(self, identity, destination, archive_size):
        # Caller holds the image lock. The object lock also excludes pruning.
        alias = self.aliases / (identity + ".json")
        if not regular(alias):
            return None
        try:
            info = json.loads(alias.read_text(encoding="utf-8"))
            key = info.get("sha256", "")
            if not isinstance(key, str) or not SHA.fullmatch(key) or info.get("verified_image_sha256") != identity:
                return None
        except (ValueError, AttributeError):
            return None
        with self.lock(key):
            obj = self.objects / key
            meta = self.metadata / (key + ".json")
            if not regular(obj) or not regular(meta):
                return None
            try:
                record = json.loads(meta.read_text(encoding="utf-8"))
                size = obj.stat().st_size
                source = record.get("source", "")
                if (record.get("sha256") != key or record.get("size") != size
                        or (archive_size and size != archive_size)
                        or urllib.parse.urlsplit(source).scheme != "https"):
                    return None
            except (ValueError, AttributeError, TypeError):
                return None
            self._copy(obj, destination)
            self.record(key, "verified-local", size)
            info = obj.stat()
            return {"sha256": key, "size": size, "source": source, "status": "historical",
                    "stamp": [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns]}

    def invalidate_base_os(self, identity, receipt):
        if not SHA.fullmatch(identity):
            raise ValueError("invalid image identity")
        key = receipt.get("sha256", "")
        if not SHA.fullmatch(key) or receipt.get("status") != "historical":
            raise ValueError("invalid base OS receipt")
        lock_key = hashlib.sha256(("image:" + identity).encode()).hexdigest()
        with self.lock(lock_key), self.lock(key):
            alias = self.aliases / (identity + ".json")
            obj = self.objects / key
            if not regular(alias) or not regular(obj):
                return False
            try:
                current = json.loads(alias.read_text(encoding="utf-8"))
            except ValueError:
                return False
            info = obj.stat()
            stamp = [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns]
            if (not isinstance(current, dict) or current.get("sha256") != key
                    or current.get("verified_image_sha256") != identity or stamp != receipt.get("stamp")):
                return False
            alias.unlink()
            obj.unlink()
            (self.metadata / (key + ".json")).unlink(missing_ok=True)
            return True

    def fetch_image(self, url, identity, image_size, destination, archive_size=None, base_os=False):
        # The official extracted-image digest identifies the archive before its
        # compressed digest is known. Keep interrupted transfers under that key.
        if not SHA.fullmatch(identity) or urllib.parse.urlsplit(url).scheme != "https":
            raise ValueError("invalid image identity or URL")
        lock_key = hashlib.sha256(("image:" + identity).encode()).hexdigest()
        with self.lock(lock_key):
            if base_os:
                hit = self.base_os_hit(identity, destination, archive_size)
                if hit:
                    print(f"BASE_OS_CACHE_HIT image_sha256={identity}")
                    return hit
            elif self.alias_get(identity, destination):
                print(f"BASE_OS_CACHE_HIT image_sha256={identity}")
                return
            partial_key = ("image-" + identity + "-" + hashlib.sha256(
                json.dumps([url, image_size, archive_size]).encode()).hexdigest()
                if base_os else "image-" + identity)
            directory = safe_directory(self.partial / (partial_key + "-resume"))
            archive = directory / "image.xz"
            if archive.is_symlink() or (archive.exists() and not regular(archive)):
                raise ValueError("unsafe image partial")
            if any(path.name != "image.xz" for path in directory.iterdir()):
                raise ValueError("unexpected image partial contents")
            offset = archive.stat().st_size if archive.exists() else 0
            if archive_size is not None and offset > archive_size:
                archive.unlink()
                offset = 0
            transferred = 0
            if archive_size is None or offset != archive_size or not offset:
                headers = {"Range": f"bytes={offset}-"} if offset else {}
                request = urllib.request.Request(url, headers=headers)
                try:
                    response = urllib.request.urlopen(request, timeout=120)
                except urllib.error.HTTPError as error:
                    if error.code != 416 or not offset:
                        raise
                    response = None
                if response is not None:
                    with response:
                        if urllib.parse.urlsplit(response.geturl()).scheme != "https":
                            raise ValueError("insecure redirect")
                        status = getattr(response, "status", 200)
                        if status == 206:
                            if not offset or not response.headers.get("Content-Range", "").startswith(f"bytes {offset}-"):
                                raise ValueError("invalid range response")
                        elif status == 200:
                            offset = 0
                        else:
                            raise ValueError("unexpected HTTP status")
                        expected_transfer = getattr(response, "headers", {}).get("Content-Length")
                        with archive.open("ab" if offset else "wb") as stream:
                            for chunk in iter(lambda: response.read(CHUNK), b""):
                                stream.write(chunk)
                                transferred += len(chunk)
                                if archive_size is not None and stream.tell() > archive_size:
                                    raise ValueError("archive exceeds expected size")
                        if expected_transfer is not None and transferred != int(expected_transfer):
                            raise ValueError("incomplete image transfer; partial retained")
            if archive_size is not None and archive.stat().st_size != archive_size:
                raise ValueError("archive size mismatch; partial retained")
            try:
                validate_base_image(archive, identity, image_size)
            except (ValueError, EOFError, lzma.LZMAError):
                archive.unlink(missing_ok=True)
                directory.rmdir()
                raise
            key = digest(archive)
            self.put(key, archive, provenance=urllib.parse.urlsplit(url)._replace(query="", fragment="").geturl())
            self.alias_put(identity, key)
            if base_os:
                result = self.base_os_hit(identity, destination, archive_size)
                if not result:
                    raise ValueError("verified archive disappeared")
                result["status"] = "observed"
            elif not self.get(key, destination):
                raise ValueError("verified archive disappeared")
            archive.unlink()
            directory.rmdir()
            print(f"BASE_OS_CACHE_MISS image_sha256={identity} transferred_bytes={transferred}")
            return result if base_os else None

    def fetch(self, url, key, destination, size=None, allow_http=False):
        scheme = urllib.parse.urlsplit(url).scheme
        if scheme != "https" and not (allow_http and scheme == "http"):
            raise ValueError("download requires HTTPS")
        with self.lock(key):
            obj = self.objects / key
            part = self.partial / key
            for path in (obj, part):
                if path.is_symlink() or (path.exists() and not regular(path)):
                    raise ValueError(f"unsafe cache entry: {path}")
            if obj.exists():
                if self._copy_verified(obj, destination, key, size):
                    self.record(key, urllib.parse.urlsplit(url)._replace(query="", fragment="").geturl(), obj.stat().st_size)
                    print(f"CACHE_HIT sha256={key} transferred_bytes=0")
                    return True
                obj.unlink()
            hit = False
            transferred = 0
            if not hit:
                offset = part.stat().st_size if part.exists() else 0
                if size is not None and offset >= size:
                    if offset == size and digest(part) == key:
                        os.replace(part, obj)
                    else:
                        part.unlink()
                        offset = 0
                if not obj.exists():
                    headers = {"Range": f"bytes={offset}-"} if offset else {}
                    request = urllib.request.Request(url, headers=headers)
                    with urllib.request.urlopen(request, timeout=120) as response:
                        if urllib.parse.urlsplit(response.geturl()).scheme != "https" and not allow_http:
                            raise ValueError("insecure redirect")
                        if response.status == 206:
                            if not offset or not response.headers.get("Content-Range", "").startswith(f"bytes {offset}-"):
                                raise ValueError("invalid range response")
                        elif response.status == 200:
                            offset = 0
                        else:
                            raise ValueError("unexpected HTTP status")
                        with part.open("ab" if offset else "wb") as stream:
                            for chunk in iter(lambda: response.read(CHUNK), b""):
                                stream.write(chunk)
                                transferred += len(chunk)
                                if size is not None and stream.tell() > size:
                                    raise ValueError("download exceeds expected size")
                    if (size is not None and part.stat().st_size != size) or digest(part) != key:
                        # Keep a short partial for a later range request.
                        if size is None or part.stat().st_size >= size:
                            part.unlink()
                        print(f"CACHE_VERIFY_FAILURE sha256={key} transferred_bytes={transferred}")
                        raise ValueError("download size or SHA-256 mismatch")
                    os.replace(part, obj)
            self.record(key, urllib.parse.urlsplit(url)._replace(query="", fragment="").geturl(), obj.stat().st_size)
            self._copy(obj, destination)
            print(f"CACHE_{'HIT' if hit else 'MISS'} sha256={key} transferred_bytes={transferred}")
            return hit

    @staticmethod
    def decoded_lock(identity):
        return hashlib.sha256(("decoded-base-os:" + identity).encode()).hexdigest()

    def decoded_directory(self, create=False):
        return safe_directory(self.root / "decoded-base-os", create)

    def clone_decoded(self, source, destination, identity, size):
        import errno
        import fcntl
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        temporary = None
        try:
            with os.fdopen(fd, "rb") as stream:
                info = os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode):
                    raise ValueError("unsafe decoded object")
                if info.st_size != size:
                    return None
                out_fd, temporary = tempfile.mkstemp(dir=destination.parent)
                with os.fdopen(out_fd, "w+b") as output:
                    try:
                        fcntl.ioctl(output.fileno(), 0x40049409, stream.fileno())
                        lane = "reflink"
                    except OSError as error:
                        if error.errno not in (errno.EXDEV, errno.EOPNOTSUPP, errno.ENOTTY, errno.EINVAL, errno.ENOSYS):
                            raise
                        output.seek(0)
                        output.truncate(0)
                        lane = "copy"
                    observed, count = hashlib.sha256(), 0
                    reader = output if lane == "reflink" else stream
                    if lane == "reflink":
                        output.seek(0)
                    for chunk in iter(lambda: reader.read(CHUNK), b""):
                        count += len(chunk)
                        if count > size:
                            return None
                        observed.update(chunk)
                        if lane == "copy":
                            output.write(chunk)
                if count != size or observed.hexdigest() != identity:
                    return None
                os.link(temporary, destination)
                return lane
        finally:
            if temporary is not None:
                os.unlink(temporary)

    def materialize_decoded(self, archive, identity, size, destination):
        if not SHA.fullmatch(identity) or size <= 0:
            raise ValueError("invalid decoded image identity")
        directory = self.decoded_directory(True)
        obj = directory / (identity + ".img")
        meta = directory / (identity + ".json")
        destination = Path(destination)
        if destination.exists() or destination.is_symlink():
            raise ValueError("decoded destination already exists")
        with self.lock(self.decoded_lock(identity)):
            if obj.is_symlink() or (obj.exists() and not regular(obj)):
                raise ValueError("unsafe decoded cache object")
            if obj.exists():
                lane = self.clone_decoded(obj, destination, identity, size)
                if lane:
                    atomic_json(meta, {"sha256": identity, "size": size, "last_used_at": time.time()})
                    print(f"BASE_OS_DECODED_HIT materialization={lane}")
                    return
                obj.unlink()
                meta.unlink(missing_ok=True)
                print("BASE_OS_DECODED_INVALID")
            fd, temporary = tempfile.mkstemp(prefix="." + identity + ".", suffix=".tmp", dir=directory)
            process = None
            try:
                observed, count = hashlib.sha256(), 0
                with os.fdopen(fd, "wb") as output:
                    process = subprocess.Popen(["xz", "-T0", "-dc", "--", str(archive)], stdout=subprocess.PIPE)
                    try:
                        for chunk in iter(lambda: process.stdout.read(CHUNK), b""):
                            count += len(chunk)
                            if count > size:
                                raise ValueError("decoded image exceeds expected size")
                            observed.update(chunk)
                            output.write(chunk)
                        if process.wait() != 0:
                            raise ValueError("XZ decoder failed")
                    finally:
                        process.stdout.close()
                        if process.poll() is None:
                            process.kill()
                            process.wait()
                    if count != size or observed.hexdigest() != identity:
                        raise ValueError("decoded image size or SHA-256 mismatch")
                    output.flush()
                    os.fsync(output.fileno())
                os.replace(temporary, obj)
                temporary = None
                atomic_json(meta, {"sha256": identity, "size": size, "last_used_at": time.time()})
                lane = self.clone_decoded(obj, destination, identity, size)
                if not lane:
                    raise ValueError("published decoded object failed verification")
                print(f"BASE_OS_DECODED_MISS materialization={lane}")
            finally:
                if temporary is not None:
                    os.unlink(temporary)

    def decoded_entries(self):
        directory = self.decoded_directory()
        if not directory.exists():
            return
        for obj in directory.glob("*.img"):
            identity = obj.stem
            if not SHA.fullmatch(identity) or not regular(obj):
                continue
            meta = directory / (identity + ".json")
            try:
                used = float(json.loads(meta.read_text())["last_used_at"]) if regular(meta) else obj.stat().st_mtime
            except (ValueError, KeyError, TypeError):
                continue
            yield obj, used

    def entries(self):
        if not self.objects.exists():
            return
        for obj in self.objects.iterdir():
            if not SHA.fullmatch(obj.name) or not regular(obj):
                continue
            meta = self.metadata / (obj.name + ".json")
            if not regular(meta):
                continue
            try:
                info = json.loads(meta.read_text(encoding="utf-8"))
                used = float(info["last_used_at"])
            except (ValueError, KeyError, TypeError):
                continue
            yield obj, used

    def tree_entries(self):
        if not self.tree_metadata.exists():
            return
        for meta in self.tree_metadata.iterdir():
            if not meta.name.endswith(".json") or not regular(meta):
                continue
            key = meta.name[:-5]
            tree = self.trees / key
            if not SHA.fullmatch(key) or tree.is_symlink() or not tree.is_dir():
                continue
            try:
                used = float(json.loads(meta.read_text(encoding="utf-8"))["last_used_at"])
            except (ValueError, KeyError, TypeError):
                continue
            yield tree, used

    @staticmethod
    def tree_bytes(path):
        size = 0
        for directory, _, files in os.walk(path, followlinks=False):
            for name in files:
                item = Path(directory) / name
                if regular(item):
                    size += item.stat().st_size
        return size

    @staticmethod
    def tree_reclaim_bytes(path):
        # Count only unshared inodes. Hard links may exist outside the tree.
        size = 0
        for directory, _, files in os.walk(path, followlinks=False):
            size += Path(directory).lstat().st_blocks * 512
            for name in files:
                item = (Path(directory) / name).lstat()
                if stat.S_ISREG(item.st_mode) and item.st_nlink == 1:
                    size += item.st_blocks * 512
        return size

    def tree_run(self, key, command):
        if not SHA.fullmatch(key) or not command:
            raise ValueError("invalid tree key or command")
        with self.lock(key):
            tree = safe_directory(self.trees / key)
            meta = self.tree_metadata / (key + ".json")
            atomic_json(meta, {"last_used_at": time.time()})
            env = dict(os.environ, PIB_MODEL_CACHE=str(tree))
            try:
                return subprocess.run(command, env=env, check=False).returncode
            finally:
                atomic_json(meta, {"last_used_at": time.time()})

    def prune(self, older_than=None, max_size=None, target_free=None, clear=False, apply=False):
        entries = [(p, used, "object", p.stat().st_size) for p, used in self.entries()]
        entries += [(p, used, "tree", self.tree_bytes(p)) for p, used in self.tree_entries()]
        entries += [(p, used, "decoded", p.stat().st_size) for p, used in self.decoded_entries()]
        entries.sort(key=lambda entry: (entry[1], entry[0].name))
        total = sum(size for _, _, _, size in entries)
        free = available_bytes(self.root)
        initial_free = free
        now = time.time()
        for obj, used, kind, size in entries:
            eligible = clear or (older_than is not None and now - used >= older_than)
            eligible |= max_size is not None and total > max_size
            eligible |= target_free is not None and free < target_free
            if not eligible:
                continue
            try:
                lock_name = self.decoded_lock(obj.stem) if kind == "decoded" else obj.name
                with self.lock(lock_name, nonblocking=True, existing=True):
                    collection = (self.entries() if kind == "object" else
                                  self.decoded_entries() if kind == "decoded" else self.tree_entries())
                    current = dict((p.name, u) for p, u in collection).get(obj.name)
                    if current is None or current != used:
                        continue
                    if kind in ("object", "decoded"):
                        st = obj.stat()
                        reclaim = st.st_blocks * 512 if st.st_nlink == 1 else 0
                    else:
                        reclaim = self.tree_reclaim_bytes(obj)
                    print(f"{'DELETE' if apply else 'WOULD_DELETE'} {kind} {obj.name} bytes={size} reclaim_estimate={reclaim}")
                    if apply:
                        if kind == "object":
                            obj.unlink()
                            (self.metadata / (obj.name + ".json")).unlink(missing_ok=True)
                        elif kind == "decoded":
                            obj.unlink()
                            obj.with_suffix(".json").unlink(missing_ok=True)
                        else:
                            shutil.rmtree(obj)
                            (self.tree_metadata / (obj.name + ".json")).unlink(missing_ok=True)
                    total -= size
                    free += reclaim
                    if apply:
                        free = available_bytes(self.root)
            except FileNotFoundError:
                print(f"SKIP_UNTRACKED {obj.name}")
            except BlockingIOError:
                print(f"SKIP_BUSY {obj.name}")
        if target_free is not None and free < target_free:
            print(f"CACHE_SPACE_TARGET_UNMET estimated_free={free} target={target_free}")
        if apply:
            actual = available_bytes(self.root)
            print(f"CACHE_FREE_BYTES actual={actual} observed_reclaimed={actual - initial_free}")

    def prune_partials(self, age, apply=False):
        directory = self.decoded_directory()
        if directory.exists():
            for part in directory.glob(".*.tmp"):
                match = re.fullmatch(r"\.([0-9a-f]{64})\.[A-Za-z0-9_]+\.tmp", part.name)
                if not match or not regular(part):
                    continue
                try:
                    with self.lock(self.decoded_lock(match.group(1)), nonblocking=True, existing=True):
                        if regular(part) and time.time() - part.stat().st_mtime >= age:
                            print(f"{'DELETE' if apply else 'WOULD_DELETE'}_DECODED_PARTIAL {part.name}")
                            if apply:
                                part.unlink()
                except (FileNotFoundError, BlockingIOError):
                    print(f"SKIP_BUSY_OR_UNTRACKED {part.name}")
        if not self.partial.exists():
            return
        for part in self.partial.iterdir():
            match = re.fullmatch(r"image-([0-9a-f]{64})-[A-Za-z0-9_-]+", part.name)
            if match and not part.is_symlink() and part.is_dir():
                lock_key = hashlib.sha256(("image:" + match.group(1)).encode()).hexdigest()
                try:
                    with self.lock(lock_key, nonblocking=True, existing=True):
                        if part.is_symlink() or not part.is_dir():
                            continue
                        children = list(part.iterdir())
                        if any(child.name != "image.xz" or not regular(child) for child in children):
                            continue
                        modified = max([part.stat().st_mtime] + [child.stat().st_mtime for child in children])
                        if time.time() - modified < age:
                            continue
                        print(f"{'DELETE' if apply else 'WOULD_DELETE'}_IMAGE_PARTIAL {part.name}")
                        if apply:
                            for child in children:
                                child.unlink()
                            part.rmdir()
                except FileNotFoundError:
                    print(f"SKIP_UNTRACKED {part.name}")
                except BlockingIOError:
                    print(f"SKIP_BUSY {part.name}")
                continue
            if not SHA.fullmatch(part.name) or not regular(part):
                continue
            try:
                with self.lock(part.name, nonblocking=True, existing=True):
                    if not regular(part) or time.time() - part.stat().st_mtime < age:
                        continue
                    print(f"{'DELETE' if apply else 'WOULD_DELETE'}_PARTIAL {part.name}")
                    if apply:
                        part.unlink()
            except FileNotFoundError:
                print(f"SKIP_UNTRACKED {part.name}")
            except BlockingIOError:
                print(f"SKIP_BUSY {part.name}")


def validate_base_image(archive, identity, image_size):
    if not SHA.fullmatch(identity) or image_size <= 0:
        raise ValueError("invalid image identity or size")
    observed = hashlib.sha256()
    received = 0
    with lzma.open(archive, "rb") as stream:
        for chunk in iter(lambda: stream.read(CHUNK), b""):
            received += len(chunk)
            if received > image_size:
                raise ValueError("extracted image exceeds expected size")
            observed.update(chunk)
    if received != image_size or observed.hexdigest() != identity:
        raise ValueError("extracted image size or SHA-256 mismatch")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    sub = parser.add_subparsers(dest="action", required=True)
    fetch = sub.add_parser("fetch")
    fetch.add_argument("url")
    fetch.add_argument("sha256")
    fetch.add_argument("destination", type=Path)
    fetch.add_argument("--size", type=int)
    base = sub.add_parser("fetch-base-os")
    base.add_argument("url")
    base.add_argument("identity")
    base.add_argument("image_size", type=int)
    base.add_argument("destination", type=Path)
    base.add_argument("receipt", type=Path)
    base.add_argument("--archive-size", type=int)
    decoded = sub.add_parser("materialize-decoded-base-os")
    decoded.add_argument("archive", type=Path)
    decoded.add_argument("identity")
    decoded.add_argument("size", type=int)
    decoded.add_argument("destination", type=Path)
    invalidate = sub.add_parser("invalidate-base-os")
    invalidate.add_argument("identity")
    invalidate.add_argument("receipt", type=Path)
    check = sub.add_parser("check-base-os")
    check.add_argument("archive", type=Path)
    check.add_argument("identity")
    check.add_argument("image_size", type=int)
    image = sub.add_parser("fetch-image")
    image.add_argument("url")
    image.add_argument("identity")
    image.add_argument("image_size", type=int)
    image.add_argument("destination", type=Path)
    image.add_argument("--archive-size", type=int)
    get = sub.add_parser("get")
    get.add_argument("sha256")
    get.add_argument("destination", type=Path)
    get.add_argument("--size", type=int)
    put = sub.add_parser("put")
    put.add_argument("sha256")
    put.add_argument("source", type=Path)
    put.add_argument("--size", type=int)
    put.add_argument("--provenance", default="local")
    alias_get = sub.add_parser("alias-get")
    alias_get.add_argument("identity")
    alias_get.add_argument("destination", type=Path)
    alias_put = sub.add_parser("alias-put")
    alias_put.add_argument("identity")
    alias_put.add_argument("sha256")
    tree = sub.add_parser("tree-run")
    tree.add_argument("key")
    tree.add_argument("command", nargs=argparse.REMAINDER)
    sub.add_parser("inspect")
    prune = sub.add_parser("prune")
    prune.add_argument("--older-than-days", type=float)
    prune.add_argument("--max-size-bytes", type=int)
    prune.add_argument("--target-free-bytes", type=int)
    prune.add_argument("--partial-older-than-days", type=float)
    prune.add_argument("--apply", action="store_true")
    clear = sub.add_parser("clear")
    clear.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    read_only = args.action in ("inspect", "prune", "clear")
    cache = Cache(args.root, create=not read_only)
    if read_only and not cache.root.exists():
        print("CACHE_EMPTY")
        return
    if args.action == "fetch":
        hit = cache.fetch(args.url, args.sha256, args.destination, args.size)
        print("CACHE_HIT" if hit else "CACHE_MISS")
    elif args.action == "fetch-base-os":
        result = cache.fetch_image(args.url, args.identity, args.image_size, args.destination,
                                   args.archive_size, base_os=True)
        atomic_json(args.receipt, result)
    elif args.action == "materialize-decoded-base-os":
        cache.materialize_decoded(args.archive, args.identity, args.size, args.destination)
    elif args.action == "invalidate-base-os":
        receipt = json.loads(args.receipt.read_text(encoding="utf-8"))
        print("BASE_OS_CACHE_INVALIDATED" if cache.invalidate_base_os(args.identity, receipt)
              else "BASE_OS_CACHE_CHANGED")
    elif args.action == "check-base-os":
        try:
            validate_base_image(args.archive, args.identity, args.image_size)
        except (ValueError, EOFError, lzma.LZMAError):
            raise SystemExit(3)
    elif args.action == "fetch-image":
        cache.fetch_image(args.url, args.identity, args.image_size, args.destination, args.archive_size)
    elif args.action == "get":
        raise SystemExit(0 if cache.get(args.sha256, args.destination, args.size) else 3)
    elif args.action == "put":
        cache.put(args.sha256, args.source, args.size, args.provenance)
    elif args.action == "alias-get":
        raise SystemExit(0 if cache.alias_get(args.identity, args.destination) else 3)
    elif args.action == "alias-put":
        cache.alias_put(args.identity, args.sha256)
    elif args.action == "tree-run":
        command = args.command[1:] if args.command[:1] == ["--"] else args.command
        raise SystemExit(cache.tree_run(args.key, command))
    elif args.action == "inspect":
        for path, used in sorted(cache.entries()):
            print(f"{path.name} bytes={path.stat().st_size} last_used_at={used}")
        for path, used in sorted(cache.tree_entries()):
            print(f"tree {path.name} bytes={cache.tree_bytes(path)} last_used_at={used}")
        for path, used in sorted(cache.decoded_entries()):
            print(f"decoded {path.name} bytes={path.stat().st_size} last_used_at={used}")
    elif args.action == "clear":
        cache.prune(clear=True, apply=args.apply)
    else:
        values = (args.older_than_days, args.max_size_bytes, args.target_free_bytes, args.partial_older_than_days)
        if all(v is None for v in values) or any(v is not None and v < 0 for v in values):
            parser.error("provide a nonnegative pruning limit")
        if any(v is not None for v in values[:3]):
            cache.prune(None if values[0] is None else values[0] * 86400,
                        values[1], values[2], apply=args.apply)
        if values[3] is not None:
            cache.prune_partials(values[3] * 86400, apply=args.apply)


if __name__ == "__main__":
    main()
