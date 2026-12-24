#!/usr/bin/env python3
"""Remove obsolete E2 image runs after a verified replacement is published."""

import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile

BUILD_LOCK = Path("/run/lock/pib-image-build.lock")
RUN = re.compile(r"[0-9]{8}T[0-9]{6}Z-v[0-9]+\.[0-9]+\.[0-9]+-[0-9]+\Z")
LEGACY = re.compile(r"pib-blockly-e2-v[0-9A-Za-z._-]+(?:\.img(?:\.zst)?(?:\.source\.sha256|\.provenance\.txt|\.manifest\.tsv|\.manifest\.json|\.manifest\.json\.sha256|\.sha256)?|\.sha256|\.manifest\.tsv|\.manifest\.json|\.provenance\.txt)\Z")


def fail(message):
    raise SystemExit(f"OBSOLETE_CLEANUP_REFUSED: {message}")


def setting(name):
    helper = Path(__file__).with_name("host-settings.py")
    return subprocess.check_output(["python3", str(helper), "get", name], text=True).strip()


def fields(path):
    return dict(line.split("=", 1) for line in path.read_text().splitlines() if "=" in line)


def mounted_paths():
    # mountinfo also records bind mounts on the same filesystem.
    with open("/proc/self/mountinfo", encoding="utf-8") as mounts:
        return [
            Path(re.sub(r"\\([0-7]{3})", lambda match: chr(int(match.group(1), 8)), line.split()[4]))
            for line in mounts
        ]

def safe_entry(path, parent):
    if path.is_symlink() or path.parent != parent or path.resolve().parent != parent.resolve():
        fail(f"unsafe entry {path}")
    if any(mount == path or path in mount.parents for mount in mounted_paths()):
        fail(f"mounted directory within {path}")
    if path.is_dir():
        for directory, dirs, files in os.walk(path, followlinks=False):
            if os.path.ismount(directory):
                fail(f"mounted directory {directory}")
            for name in dirs:
                child = Path(directory) / name
                if not child.is_symlink() and os.path.ismount(child):
                    fail(f"mounted directory {child}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep-run-id", required=True)
    parser.add_argument("--expected-root-partuuid", required=True)
    parser.add_argument("--apply", action="store_true", help="Delete the listed old runs")
    args = parser.parse_args()
    keep = args.keep_run_id
    if not RUN.fullmatch(keep) or os.geteuid() != 0:
        fail("valid keep-run-id and root are required")
    root_device = setting("root_device")
    recorded = setting("root_partuuid").lower()
    mounted = subprocess.check_output(["findmnt", "-nro", "SOURCE", "/"], text=True).strip()
    actual = subprocess.check_output(["lsblk", "-nro", "PARTUUID", root_device], text=True).splitlines()[0].lower()
    if mounted != root_device or recorded != actual or actual != args.expected_root_partuuid.lower():
        fail("root device or PARTUUID mismatch")
    stage = Path(setting("stage_root"))
    data = Path(setting("data_root"))
    helper = Path(__file__).with_name("host-settings.py")
    subprocess.run(["python3", str(helper), "check-http-storage"], check=True)
    index = Path(setting("http_state_root")) / "publications.json"
    for directory in (stage, data, stage / "runs", data / "candidate", data / "work", data / "logs"):
        if not directory.is_dir() or directory.is_symlink():
            fail(f"unsafe root {directory}")
    with (stage / ".recipe-stage.lock").open("rb") as stage_lock, BUILD_LOCK.open("rb") as build_lock:
        try:
            fcntl.flock(stage_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(build_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            fail("a build or preparation is active")
        status = fields(data / "logs" / keep / "matrix.status")
        if status.get("result") != "PASS" or status.get("run_id") != keep:
            fail("replacement run has not passed")
        if index.is_symlink() or not index.is_file():
            fail("publication index is missing or unsafe")
        published = json.loads(index.read_text(encoding="utf-8"))
        catalog = published.get("current_catalog")
        if catalog is None:
            protected = {published.get("current_run_id")}
        else:
            sources = catalog.get("sources") if isinstance(catalog, dict) else None
            if not isinstance(sources, dict) or not sources:
                fail("combined catalog has no source runs")
            protected = set(sources.values())
        if keep not in protected or any(not isinstance(run, str) or not RUN.fullmatch(run) for run in protected):
            fail("replacement run is not a source of the current published catalog")
        for run in protected:
            release = published.get("releases", {}).get(run, {})
            files = release.get("files", {})
            candidate_keep = (data / "candidate" / run).resolve()
            if not files or any(
                Path(value).is_symlink() or not Path(value).is_file()
                or Path(value).resolve().parent != candidate_keep for value in files.values()
            ):
                fail(f"publication does not identify safe candidate files for {run}")
        paths = []
        for parent in (data / "candidate", data / "work", data / "logs", stage / "runs"):
            for path in sorted(parent.iterdir()):
                if RUN.fullmatch(path.name) and path.name < keep and path.name not in protected:
                    safe_entry(path, parent)
                    paths.append(path)
        candidate = data / "candidate"
        for path in sorted(candidate.iterdir()):
            if path.is_file() and LEGACY.fullmatch(path.name):
                safe_entry(path, candidate)
                paths.append(path)
        for path in sorted((stage / "releases").iterdir()):
            if path.is_file() and not path.is_symlink() and path.name.endswith((".run", ".prepared.run")):
                run_id = path.read_text(encoding="ascii").strip()
                if RUN.fullmatch(run_id) and run_id < keep and run_id not in protected:
                    safe_entry(path, stage / "releases")
                    paths.append(path)
        status_root = data / "ci-status"
        if status_root.is_dir() and not status_root.is_symlink():
            for path in sorted(status_root.iterdir()):
                run_id = path.name.split(".", 1)[0]
                if RUN.fullmatch(run_id) and run_id < keep and run_id not in protected:
                    safe_entry(path, status_root)
                    paths.append(path)
        prepare = stage / "ci-prepare"
        if prepare.is_dir() and not prepare.is_symlink():
            for result in sorted(prepare.glob("*.result")):
                if result.is_symlink() or not result.is_file() or not result.stem.isdigit():
                    continue
                run_id = fields(result).get("run_id", "")
                if not RUN.fullmatch(run_id) or run_id >= keep or run_id in protected:
                    continue
                for path in sorted(prepare.glob(result.stem + ".*")):
                    safe_entry(path, prepare)
                    paths.append(path)
        legacy_log = re.compile(r"(?:build(?:-attempt-[0-9]+|-pib[0-9a-z-]+)?|flash-sd-[0-9a-z-]+|flash-verify|image-preflight-r1|shrink(?:-r1)?|variants-r2)\.(?:log|exit|status)\Z")
        for path in sorted((data / "logs").iterdir()):
            if (path.is_file() and legacy_log.fullmatch(path.name)) or (
                path.is_dir() and re.fullmatch(r"legacy-image-archive-[0-9A-Za-z-]+", path.name)
            ):
                safe_entry(path, data / "logs")
                paths.append(path)
        print(f"OBSOLETE_CLEANUP_KEEP={keep}", flush=True)
        for path in paths:
            print(f"{'DELETE' if args.apply else 'WOULD_DELETE'} {path}", flush=True)
        if not args.apply:
            print("OBSOLETE_CLEANUP_PLAN=PASS no_changes=YES")
            return
        # The HTTP service reads the index under the same build lock.
        old_stat = index.stat()
        published["releases"] = {run: release for run, release in published["releases"].items() if run >= keep or run in protected}
        fd, tmp = tempfile.mkstemp(prefix=".publications.", dir=index.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as out:
                json.dump(published, out, indent=2, sort_keys=True)
                out.write("\n")
                out.flush()
                os.fchmod(out.fileno(), stat.S_IMODE(old_stat.st_mode))
                os.fchown(out.fileno(), old_stat.st_uid, old_stat.st_gid)
                os.fsync(out.fileno())
            os.replace(tmp, index)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
        for path in paths:
            safe_entry(path, path.parent)
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
        print(f"OBSOLETE_CLEANUP=PASS removed={len(paths)}")
        print(f"FREE_BYTES={shutil.disk_usage(data).free}")


if __name__ == "__main__":
    main()
