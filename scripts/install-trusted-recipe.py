#!/usr/bin/env python3
"""Install and select root-owned recipe snapshots for privileged builds."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile

ROOT = Path("/usr/local/lib/pib-image-builder/recipes")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\Z")
SHA = re.compile(r"[0-9a-f]{64}\Z")


def hash_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require_root_directory(path):
    for parent in reversed((path, *path.parents)):
        st = parent.lstat()
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != 0 or st.st_mode & 0o022:
            raise ValueError(f"unsafe trusted directory: {parent}")


def ensure_root_directory(path):
    for directory in reversed((path, *path.parents)):
        if not directory.exists() and not directory.is_symlink():
            directory.mkdir(mode=0o755)
        st = directory.lstat()
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != 0 or st.st_mode & 0o022:
            raise ValueError(f"unsafe trusted directory: {directory}")


def require_root_file(path):
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid != 0 or st.st_mode & 0o022:
        raise ValueError(f"unsafe trusted file: {path}")


def install(source):
    if os.geteuid() != 0:
        raise ValueError("installation requires root")
    ensure_root_directory(ROOT)
    paths = sorted(Path(source).iterdir())
    files = [p for p in paths if p.is_file() and not p.is_symlink() and NAME.fullmatch(p.name)]
    if not files or len(files) != len(paths):
        raise ValueError("recipe must contain only regular named files")
    hashes = {path.name: hash_file(path) for path in files}
    identity = hashlib.sha256()
    for path in files:
        identity.update(path.name.encode() + b"\0" + hashes[path.name].encode() + b"\n")
    target = ROOT / identity.hexdigest()
    if target.is_symlink():
        raise ValueError(f"unsafe trusted snapshot: {target}")
    if target.exists():
        require_root_directory(target)
        if {p.name for p in target.iterdir()} != {p.name for p in files}:
            raise ValueError(f"trusted snapshot file list changed: {target}")
        for source_file in files:
            installed = target / source_file.name
            require_root_file(installed)
            if hash_file(installed) != hashes[source_file.name]:
                raise ValueError(f"trusted snapshot content changed: {installed}")
        print(target)
        return
    temporary = Path(tempfile.mkdtemp(dir=ROOT))
    try:
        for path in files:
            copied = temporary / path.name
            shutil.copyfile(path, copied)
            if hash_file(copied) != hashes[path.name]:
                raise ValueError(f"source changed while copying trusted file: {path}")
            copied.chmod(0o755 if path.stat().st_mode & 0o111 else 0o644)
        temporary.chmod(0o755)
        temporary.rename(target)
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)
    print(target)


def select(manifest):
    require_root_directory(ROOT)
    path = Path(manifest)
    if path.stat().st_size > 1024 * 1024:
        raise ValueError("recipe manifest too large")
    entries = json.loads(path.read_text(encoding="utf-8")).get("files")
    if not isinstance(entries, list) or not entries:
        raise ValueError("invalid recipe manifest")
    expected = {}
    for entry in entries:
        rel, digest = entry.get("path", ""), entry.get("sha256", "")
        name = rel.removeprefix("recipe/")
        if rel != "recipe/" + name or not NAME.fullmatch(name) or not SHA.fullmatch(digest) or name in expected:
            raise ValueError("invalid recipe entry")
        expected[name] = digest
    if "pib-build-worker" not in expected or any(name in expected for name in ("pib-build-e2-locked-variants", "pib-build-locked-variants")):
        raise ValueError("recipe must contain only the current build worker")
    for candidate in sorted(ROOT.iterdir()):
        if not SHA.fullmatch(candidate.name) or candidate.is_symlink():
            continue
        require_root_directory(candidate)
        matches = True
        for name, digest in expected.items():
            item = candidate / name
            if not item.exists() and not item.is_symlink():
                matches = False
                break
            require_root_file(item)
            if hash_file(item) != digest:
                matches = False
                break
        if matches:
            print(candidate)
            return
    raise ValueError("no matching trusted recipe snapshot")


if __name__ == "__main__":
    try:
        if len(sys.argv) != 3 or sys.argv[1] not in ("install", "select"):
            raise ValueError("usage: pib-trusted-recipe install DIRECTORY | select MANIFEST")
        (install if sys.argv[1] == "install" else select)(sys.argv[2])
    except (OSError, ValueError, TypeError, AttributeError) as error:
        sys.exit(f"TRUSTED_RECIPE_ERROR: {error}")
