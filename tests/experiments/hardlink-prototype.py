#!/usr/bin/env python3
"""Root-only, private-directory experiment. No production service or CLI is installed."""
import contextlib
import fcntl
import hashlib
import io
import os
from pathlib import Path
import pwd
import re
import secrets
import stat
import subprocess
import tempfile
from unittest.mock import patch

CHUNK = 1024 * 1024


def identity(value, size):
    if not re.fullmatch(r"[0-9a-f]{64}", value) or size <= 0:
        raise ValueError("invalid identity")


class Prototype:
    """Caller supplies trusted cache and already-open run directory descriptors."""
    def __init__(self, directory, owner_uid=0):
        self.owner_uid = owner_uid
        self.fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        info = os.fstat(self.fd)
        if info.st_uid != self.owner_uid or info.st_mode & 0o022:
            os.close(self.fd)
            raise ValueError("cache directory must be root-owned and protected")

    def close(self):
        os.close(self.fd)

    @contextlib.contextmanager
    def lock(self):
        fd = os.open(".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600,
                     dir_fd=self.fd)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != self.owner_uid or info.st_mode & 0o077:
                raise ValueError("unsafe lock")
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)

    def inspect(self, name, size):
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                     dir_fd=self.fd)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != self.owner_uid
                    or info.st_mode & 0o222 or info.st_size != size):
                raise ValueError("unsafe cache object")
            # Only this publisher may create entries in the protected directory.
            # Content was hashed before atomic publication. Do not reread it here.
            return info

    def publish(self, source, name, size):
        identity(name, size)
        with self.lock():
            try:
                self.inspect(name, size)
                return "hit"
            except FileNotFoundError:
                pass
            temporary = ".tmp-" + secrets.token_hex(16)
            fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY |
                         os.O_NOFOLLOW, 0o600, dir_fd=self.fd)
            try:
                digest, count = hashlib.sha256(), 0
                with os.fdopen(fd, "wb") as stream:
                    for chunk in iter(lambda: source.read(CHUNK), b""):
                        count += len(chunk)
                        if count > size:
                            raise ValueError("input too large")
                        digest.update(chunk)
                        stream.write(chunk)
                    if count != size or digest.hexdigest() != name:
                        raise ValueError("input identity mismatch")
                    stream.flush()
                    os.fchmod(stream.fileno(), 0o444)
                    os.fsync(stream.fileno())
                os.link(temporary, name, src_dir_fd=self.fd, dst_dir_fd=self.fd,
                        follow_symlinks=False)
                os.fsync(self.fd)
                return "published"
            finally:
                os.unlink(temporary, dir_fd=self.fd)

    def link(self, name, size, run_fd):
        identity(name, size)
        with self.lock():
            source = self.inspect(name, size)
            # Fixed destination name. Never remove entries in the untrusted run directory.
            os.link(name, "base.img", src_dir_fd=self.fd, dst_dir_fd=run_fd,
                    follow_symlinks=False)
            fd = os.open("base.img", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                         dir_fd=run_fd)
            try:
                if not os.path.samestat(source, os.fstat(fd)):
                    raise ValueError("run link replaced")
            finally:
                os.close(fd)

    def evict(self, name, size):
        identity(name, size)
        with self.lock():
            info = self.inspect(name, size)
            if info.st_nlink != 1:
                return False
            os.unlink(name, dir_fd=self.fd)
            os.fsync(self.fd)
            return True


def main():
    if os.geteuid() != 0:
        raise SystemExit("Run only in an isolated Linux test environment as root")
    account = pwd.getpwnam("nobody")
    data = b"private fixture" * 10000
    name = hashlib.sha256(data).hexdigest()
    with tempfile.TemporaryDirectory(prefix="pib-hardlink-prototype-") as tmp:
        root = Path(tmp)
        root.chmod(0o755)
        cache, run = root / "cache", root / "run"
        cache.mkdir(mode=0o755)
        run.mkdir()
        os.chown(run, account.pw_uid, account.pw_gid)
        helper = Prototype(cache)
        run_fd = os.open(run, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            try:
                helper.publish(io.BytesIO(b"wrong"), name, len(data))
            except ValueError:
                pass
            else:
                raise AssertionError("invalid input accepted")
            assert not (cache / name).exists()
            try:
                helper.publish(io.BytesIO(data + b"x"), name, len(data))
            except ValueError:
                pass
            else:
                raise AssertionError("oversized input accepted")
            assert not (cache / name).exists()
            assert helper.publish(io.BytesIO(data), name, len(data)) == "published"
            # Cache hits, linking and eviction must not compute another digest.
            with patch.object(hashlib, "sha256", side_effect=AssertionError("unexpected hash")):
                assert helper.publish(io.BytesIO(data), name, len(data)) == "hit"
                helper.link(name, len(data), run_fd)
            assert os.path.samestat((cache / name).stat(), (run / "base.img").stat())
            try:
                helper.link(name, len(data), run_fd)
            except FileExistsError:
                pass
            else:
                raise AssertionError("existing run link overwritten")
            code = """import os, sys
p = sys.argv[1]
for action in (lambda: os.chmod(p, 0o644), lambda: os.open(p, os.O_WRONLY)):
    try: action()
    except PermissionError: pass
    else: raise SystemExit('unexpected write authority')
os.unlink(p)
"""
            assert not helper.evict(name, len(data))
            subprocess.run(["runuser", "-u", "nobody", "--", "python3", "-c",
                            code, str(run / "base.img")], check=True)
            with patch.object(hashlib, "sha256", side_effect=AssertionError("unexpected hash")):
                assert helper.evict(name, len(data))
            assert not (cache / name).exists()

            # Simulate storage or privileged modification. Metadata alone cannot
            # detect this; the downstream full-image digest must still reject it.
            assert helper.publish(io.BytesIO(data), name, len(data)) == "published"
            obj = cache / name
            obj.chmod(0o644)
            with obj.open("r+b") as stream:
                stream.write(b"X")
            obj.chmod(0o444)
            helper.link(name, len(data), run_fd)
            with (run / "base.img").open("rb") as stream:
                digest = hashlib.sha256()
                for chunk in iter(lambda: stream.read(CHUNK), b""):
                    digest.update(chunk)
            assert digest.hexdigest() != name
            (run / "base.img").unlink()
            assert helper.evict(name, len(data))
        finally:
            os.close(run_fd)
            helper.close()
    print("HARDLINK_PROTOTYPE=PASS")


def same_user_fixture():
    """Exercise mechanics without privilege. This cannot prove write protection."""
    if os.geteuid() == 0:
        raise SystemExit("Use the root test when running as root")
    data = b"private ARM fixture" * 10000
    name = hashlib.sha256(data).hexdigest()
    with tempfile.TemporaryDirectory(prefix="pib-hardlink-fixture-") as tmp:
        root = Path(tmp)
        cache, run = root / "cache", root / "run"
        cache.mkdir()
        run.mkdir()
        helper = Prototype(cache, owner_uid=os.geteuid())
        run_fd = os.open(run, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            assert helper.publish(io.BytesIO(data), name, len(data)) == "published"
            # Cache hits, linking and eviction must not compute another digest.
            with patch.object(hashlib, "sha256", side_effect=AssertionError("unexpected hash")):
                assert helper.publish(io.BytesIO(data), name, len(data)) == "hit"
                helper.link(name, len(data), run_fd)
            assert os.path.samestat((cache / name).stat(), (run / "base.img").stat())
            assert not helper.evict(name, len(data))
            (run / "base.img").unlink()
            assert helper.evict(name, len(data))
        finally:
            os.close(run_fd)
            helper.close()
    print("SAME_USER_FIXTURE=PASS WRITE_PROTECTION=UNTESTED")


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["--same-user-fixture"]:
        same_user_fixture()
    elif sys.argv[1:]:
        raise SystemExit("unexpected arguments")
    else:
        main()