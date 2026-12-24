#!/usr/bin/env python3
"""Resolve host settings and render host-specific copies of the E2 recipe."""
import argparse
import json
import os
import posixpath
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile

CONFIG = Path("/etc/pib-image-builder/host.json")


def command(*args):
    return subprocess.check_output(args, text=True).strip()


def safe_path(value):
    # Templates contain shell, systemd and sudoers syntax. Limit substitutions
    # to characters which have the same meaning in each context.
    if not isinstance(value, str) or not re.fullmatch(r"/[A-Za-z0-9_./-]+", value) or ".." in Path(value).parts or posixpath.normpath(value) != value:
        raise ValueError(f"expected a simple absolute path: {value}")
    return value.rstrip("/") or "/"


def existing_ancestor(path):
    probe = Path(path)
    while not probe.exists():
        probe = probe.parent
    return probe


def storage_device(path):
    device = command("findmnt", "-nro", "SOURCE", "--target", str(existing_ancestor(path)))
    if not re.fullmatch(r"/dev/[A-Za-z0-9_./-]+", device):
        raise ValueError(f"{path} must reside on a local block filesystem, got {device}")
    return device


def preflight(config):
    import platform
    if platform.machine() != "aarch64":
        raise ValueError("the current build recipe requires ARM64 Linux")
    release = platform.freedesktop_os_release()
    if release.get("ID") not in ("debian", "raspbian") or release.get("VERSION_CODENAME") != "trixie":
        raise ValueError("the pinned Docker packages require Debian/Raspberry Pi OS trixie")
    print(f"HOST_PREFLIGHT account={config['user']} root={config['root_device']} "
          f"partuuid={config['root_partuuid']}")
    for name in ("stage", "cache", "data"):
        probe = existing_ancestor(config[name + "_root"])
        fs = command("findmnt", "-nro", "FSTYPE", "--target", str(probe))
        if fs not in ("ext4", "xfs", "btrfs"):
            raise ValueError(f"{name} requires a local POSIX filesystem, got {fs}")
        info = os.statvfs(probe)
        free = info.f_bavail * info.f_frsize
        print(f"HOST_STORAGE name={name} device={config[name + '_device']} filesystem={fs} free_bytes={free}")
        if name == "data" and free < 107374182400:
            raise ValueError("build data filesystem requires at least 100 GiB free")
    for tool in ("apt-get", "bash", "findmnt", "lsblk", "systemctl", "systemd-run", "systemd-analyze", "systemd-tmpfiles"):
        if shutil.which(tool) is None:
            raise ValueError(f"{tool} must be available before bootstrap")
    if not Path("/run/systemd/system").is_dir():
        raise ValueError("the host must be booted with systemd")
    for tool in ("docker", "kpartx", "sfdisk", "units", "qemu-aarch64-static", "zstd", "tmux"):
        status = "present" if shutil.which(tool) else "installed-by-bootstrap"
        print(f"HOST_TOOL name={tool} status={status}")
    loop = Path("/dev/loop-control")
    if loop.is_char_device():
        print("HOST_KERNEL loop_control=present")
    else:
        print("HOST_KERNEL loop_control=missing; verify kernel loop support before building")
    print("HOST_KERNEL mount_and_loop_operations=checked_after_bootstrap")
    print("HOST_PREFLIGHT=PASS")


def validate_locations(stage, cache, data):
    stage, cache, data = map(Path, (stage, cache, data))
    if stage == data or stage in data.parents or data in stage.parents:
        raise ValueError("stage and build data directories must be disjoint")
    if cache == data or cache in data.parents or data in cache.parents:
        raise ValueError("cache and build data directories must be disjoint")
    if cache == stage or cache in stage.parents:
        raise ValueError("cache cannot contain the stage directory")
    if stage in cache.parents and cache.relative_to(stage).parts[0] != "cache":
        raise ValueError("a cache inside the stage must be under its cache directory")


def resolve(user, stage, cache, keys, partuuid, data, policy=None):
    import pwd
    import grp
    user = user or os.environ.get("SUDO_USER", "")
    if not re.fullmatch(r"[a-z_][a-z0-9_-]*\$?", user) or user == "root":
        raise ValueError("select a non-root account with --user or invoke through sudo")
    try:
        account = pwd.getpwnam(user)
    except KeyError:
        raise ValueError(f"build account does not exist: {user}") from None
    if account.pw_uid == 0:
        raise ValueError("build account must be non-root")
    group = grp.getgrgid(account.pw_gid).gr_name
    if not re.fullmatch(r"[a-z_][a-z0-9_-]*\$?", group):
        raise ValueError("unsupported primary group name")
    home = safe_path(account.pw_dir)
    stage = safe_path(stage or home + "/e2-stage")
    cache = safe_path(cache or stage + "/cache/downloads")
    data = safe_path(data or "/var/lib/pib-image-build/e2")
    keys = safe_path(keys)
    for label, path in (("stage", Path(stage)), ("cache", Path(cache)), ("data", Path(data))):
        if path in (Path("/"), Path(home)) or len(path.parts) < 3:
            raise ValueError(f"{label} must be a dedicated directory")
        for parent in (path, *path.parents):
            if parent.is_symlink():
                raise ValueError(f"symlink in {label} path: {parent}")
        if path.exists() and (not path.is_dir() or path.stat().st_uid != account.pw_uid):
            raise ValueError(f"existing {label} must be owned by {user}")
    validate_locations(stage, cache, data)
    device = command("findmnt", "-nro", "SOURCE", "/")
    if not re.fullmatch(r"/dev/[A-Za-z0-9_./-]+", device):
        raise ValueError("root must be a directly identifiable block device")
    actual_partuuid = command("lsblk", "-dnro", "PARTUUID", device)
    if not actual_partuuid or actual_partuuid != partuuid:
        raise ValueError("root PARTUUID does not match the requested identity")
    if not Path(keys).is_file() or Path(keys).is_symlink():
        raise ValueError("authorized keys input must be a regular file")
    validator = Path(__file__).resolve().parents[1] / "recipe/pib-e2-public-keys.py"
    subprocess.run([sys.executable, str(validator), keys], stdout=subprocess.DEVNULL, check=True)
    return dict(schema_version=1, user=user, group=group, home=home,
                stage_root=stage, cache_root=cache, data_root=data, authorized_keys=keys,
                stage_device=storage_device(stage), cache_device=storage_device(cache), data_device=storage_device(data),
                root_device=device, root_partuuid=partuuid, cache_policy=policy or {})


def validate(config):
    required = {"schema_version", "user", "group", "home", "stage_root", "cache_root",
                "data_root", "authorized_keys", "stage_device", "cache_device", "data_device",
                "root_device", "root_partuuid"}
    if not isinstance(config, dict) or set(config) - required - {"cache_policy"} or required - set(config):
        raise ValueError("invalid host settings fields")
    if type(config["schema_version"]) is not int or config["schema_version"] != 1:
        raise ValueError("unsupported host settings version")
    if any(not isinstance(config[key], str) for key in required - {"schema_version"}):
        raise ValueError("host settings values must be strings")
    for key in ("user", "group"):
        if not re.fullmatch(r"[a-z_][a-z0-9_-]*\$?", config[key]) or config[key] == "root":
            raise ValueError(f"invalid {key}")
    for key in ("home", "stage_root", "cache_root", "data_root", "authorized_keys"):
        safe_path(config[key])
    for key in ("root_device", "stage_device", "cache_device", "data_device"):
        if not re.fullmatch(r"/dev/[A-Za-z0-9_./-]+", config[key]) or posixpath.normpath(config[key]) != config[key]:
            raise ValueError(f"invalid {key}")
    if not re.fullmatch(r"[0-9a-fA-F]+(?:-[0-9a-fA-F]+)+", config["root_partuuid"]):
        raise ValueError("invalid root PARTUUID")
    validate_locations(config["stage_root"], config["cache_root"], config["data_root"])
    policy = config.get("cache_policy", {})
    allowed = {"max_age_days", "max_size_bytes", "target_free_bytes", "partial_age_days"}
    if not isinstance(policy, dict) or set(policy) - allowed:
        raise ValueError("invalid cache policy")
    if any(type(value) is not int or value <= 0 for value in policy.values()):
        raise ValueError("cache policy limits must be positive integers")
    return config


def check_storage(config):
    for name in ("stage", "cache", "data"):
        path = Path(config[name + "_root"])
        for parent in (path, *path.parents):
            if parent.is_symlink():
                raise ValueError(f"symlink in {name} path: {parent}")
        if storage_device(path) != config[name + "_device"]:
            raise ValueError(f"{name} filesystem changed: {path}")


def load_config():
    for path in (CONFIG.parent, CONFIG):
        st = path.lstat()
        if st.st_uid != 0 or st.st_mode & 0o022 or stat.S_ISLNK(st.st_mode):
            raise ValueError(f"unsafe host settings: {path}")
    if not CONFIG.is_file():
        raise ValueError("host settings is not a regular file")
    return validate(json.loads(CONFIG.read_text(encoding="utf-8")))


HOST_USER_FILES = {
    "bootstrap-pib-e2-host-install.sh", "update-pib-e2-host-helpers-install.sh",
    "recover-build-host-space-install.sh",
    "pib-e2-bootstrap-runner", "pib-e2-check-runner",
    "pib-e2-ci-runner-privileged", "pib-e2-ci-runner.sudoers",
    "pib-e2-build-lock.conf", "pib-e2-image-http.service",
    "pib-e2-ci-prepare-worker", "pib-e2-ci-build",
    "pib-e2-set-build-password", "pib-e2-mark-release-prepared",
    "pib-e2-mark-release-ready", "pib-e2-run-locked-variants",
    "pib-build-e2-locked-variants", "pib-build-e2-variants",
    "pib-build-e2-image", "pib-e2-run-payload",
    "pib-e2-finalize-inputs", "pib-e2-prepare-inputs",
    "pib-e2-ci-image-http-server",
    "bootstrap-pib-e2-host.sh",
    "cleanup-failed-build-raw.sh", "recover-build-host-space.sh",
    "update-pib-e2-host-helpers.sh",
}


def render(text, name, cfg):
    # These paths refer to the host in every recipe file. /home/pib/app
    # and other target-image paths must remain unchanged.
    for old, new in (
        ("/home/pib/e2-stage", cfg["stage_root"]),
        ("/var/lib/pib-image-build/e2", cfg["data_root"]),
        ("/home/pib/.local/state/pib-e2-image-http", cfg["home"] + "/.local/state/pib-e2-image-http"),
        ("/dev/nvme0n1p2", cfg["root_device"]),
        ("33b0dc54-02", cfg["root_partuuid"]),
        ("$staging_root/cache/downloads", cfg["cache_root"]),
    ):
        text = text.replace(old, new)
    text = text.replace(cfg["stage_root"] + "/tools/pishrink-", "/usr/local/lib/pib-image-build/pishrink-")
    if name in ("pib-build-e2-locked-variants", "pib-build-e2-variants", "pib-build-e2-image"):
        text = text.replace("/home/pib/.ssh/authorized_keys", cfg["authorized_keys"])
    if name == "pib-e2-image-http.service":
        text = text.replace("WorkingDirectory=/home/pib", f'WorkingDirectory={cfg["home"]}')
    if name in HOST_USER_FILES:
        user, group = cfg["user"], cfg["group"]
        replacements = (
            ("root:pib:660", f"root:{group}:660"), ("root:pib", f"root:{group}"),
            ("pib:pib", f"{user}:{group}"), ("-o pib", f"-o {user}"),
            ("-g pib", f"-g {group}"), ("id -gn pib", f"id -gn {user}"),
            ("id -nG pib", f"id -nG {user}"), ("id pib", f"id {user}"),
            ("== pib", f"== {user}"), ("User=pib", f"User={user}"),
            ("Group=pib", f"Group={group}"), ("--uid=pib", f"--uid={user}"),
            ("--gid=pib", f"--gid={group}"), ("grp.getgrnam(\"pib\")", f"grp.getgrnam(\"{group}\")"),
            ("chgrp pib", f"chgrp {group}"), ("root pib -", f"root {group} -"),
            ("getent group pib", f"getent group {group}"),
            ("pib ALL=(root)", f"{user} ALL=(root)"),
            ("--home=/home/pib", f"--home={cfg['home']}"),
        )
        for old, new in replacements:
            text = text.replace(old, new)
    if name in ("bootstrap-pib-e2-host-install.sh", "bootstrap-pib-e2-host.sh", "pib-e2-bootstrap-runner"):
        text = text.replace('chown -R pib:', f'chown -R {cfg["user"]}:')
        text = text.replace('install -d -o pib -g pib', f'install -d -o {cfg["user"]} -g {cfg["group"]}')
    if name == "pib-e2-bootstrap-runner":
        text = text.replace('getent group pib', f'getent group {cfg["group"]}')
        text = text.replace('usermod -aG docker pib', f'usermod -aG docker {cfg["user"]}')
        text = text.replace('chown root:pib', f'chown root:{cfg["group"]}')
        text = text.replace("a Group=pi", f'a Group={cfg["group"]}')
    if name in ("bootstrap-pib-e2-host-install.sh", "bootstrap-pib-e2-host.sh"):
        text = text.replace('chown -R pib:', f'chown -R {cfg["user"]}:')
    if name.startswith("pib-e2-") and name in {
        "pib-e2-acquire-assets", "pib-e2-acquire-base-os", "pib-e2-acquire-containers",
        "pib-e2-acquire-ollama", "pib-e2-fork-prepared-run", "pib-e2-prepare-inputs", "pib-e2-prepare-payload",
        "pib-e2-prepare-payload", "pib-e2-resolve-version",
    }:
        text = text.replace(
            r'[[ "$root_source" =~ ^/dev/nvme[0-9]+n[0-9]+p[0-9]+$ ]]',
            f'[[ "$root_source" == {cfg["root_device"]} ]]',
        )
    if name in {
        "pib-e2-acquire-assets", "pib-e2-acquire-base-os", "pib-e2-acquire-containers",
        "pib-e2-acquire-ollama", "pib-e2-prepare-payload", "pib-e2-fork-prepared-run",
        "pib-e2-resolve-version",
    }:
        for variable in ("staging_root", "runs"):
            text = text.replace(f'--target "${variable}")" == "$root_source"',
                                f'--target "${variable}")" == {cfg["stage_device"]}')
        text = text.replace('"$data_source" == "$root_source"',
                            f'"$data_source" == {cfg["stage_device"]}')
    if name == "pib-e2-bootstrap-runner":
        start = text.index("data_mount=")
        end = text.index('[[ ! -L "$data_root" ]]', start)
        replacement = ('data_probe="$data_root"\n'
                       'while [[ ! -e "$data_probe" ]]; do data_probe="$(dirname -- "$data_probe")"; done\n'
                       'data_mount="$(findmnt -nro SOURCE --target "$data_probe")"\n'
                       f'[[ "$data_mount" == {cfg["data_device"]} ]] || die "build data filesystem changed"\n')
        text = text[:start] + replacement + text[end:]
        text = text.replace('df -B1 --output=avail / |', 'df -B1 --output=avail "$data_probe" |')
        for variable, device in (("path", "data_device"), ("staging_root", "stage_device"),
                                 ("staging_root/runs", "stage_device")):
            text = text.replace(f'$(stat -c %d "${variable}")" == "$(stat -c %d /)"',
                                f'$(findmnt -nro SOURCE --target "${variable}")" == {cfg[device]}')

    if name == "pib-e2-bootstrap-runner":
        marker = "\n/usr/local/sbin/pib-e2-check-runner\n"
        text = text.replace(marker, f'\ninstall -d -o {cfg["user"]} -g {cfg["group"]} -m 0750 {cfg["cache_root"]}\n' + marker.lstrip("\n"))
    if name == "pib-e2-ci-runner-privileged":
        marker = '[[ "\u0024{SUDO_USER:-}" == '
        guards = ""
        for kind in ("stage", "cache", "data"):
            path, device = cfg[kind + "_root"], cfg[kind + "_device"]
            guards += f'[[ -d {path} && ! -L {path} && "$(realpath -e -- {path})" == {path} && "$(findmnt -nro SOURCE --target {path})" == {device} ]] || die "{kind} filesystem changed"\n'
        text = text.replace(marker, guards + marker)
    if name == "pib-e2-prepare-inputs":
        policy = cfg.get("cache_policy", {})
        options = {"max_age_days": "--older-than-days", "max_size_bytes": "--max-size-bytes",
                   "target_free_bytes": "--target-free-bytes", "partial_age_days": "--partial-older-than-days"}
        flags = " ".join(f"{options[key]} {value}" for key, value in sorted(policy.items()))
        if flags:
            marker = 'pib_e2_wait_lock 9 shared image-build "$admission_deadline" || exit $?\n'
            if marker not in text:
                marker = "wait_for_lock -s 9 image-build\n"
            if marker not in text:
                raise ValueError("preparation cache policy insertion point is missing")
            command = f'python3 "$stage/pib_download_cache.py" --root {cfg["cache_root"]} prune {flags} --apply\n'
            text = text.replace(marker, marker + command)
    if name == "bootstrap-pib-e2-host-install.sh":
        text = text.replace('bash "$recipe_target/pib-e2-check-runner"', "/usr/local/sbin/pib-e2-check-runner")
    if name in ("cleanup-failed-build-raw.sh", "recover-build-host-space.sh", "recover-build-host-space-install.sh"):
        text = text.replace("df -B1 --output=avail /", f'df -B1 --output=avail {cfg["data_root"]}')
    if name == "pib-e2-check-runner":
        text = text.replace('"$data_source" == "$root_source"', f'"$data_source" == {cfg["data_device"]}')
    return text


def render_file(source, destination, cfg):
    source, destination = Path(source), Path(destination)
    if source.is_symlink() or not source.is_file():
        raise ValueError(f"unsafe source: {source}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    data = source.read_bytes()
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        destination.write_bytes(data)
    else:
        destination.write_text(render(text, source.name, cfg), encoding="utf-8", newline="\n")
    shutil.copymode(source, destination)


def render_tree(source, destination, cfg):
    source, destination = Path(source), Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    for path in source.iterdir():
        if path.name == "__pycache__" or path.suffix == ".pyc":
            continue
        if not path.is_file() or path.is_symlink():
            raise ValueError(f"unexpected recipe entry: {path}")
        render_file(path, destination / path.name, cfg)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("resolve", "preflight"):
        r = sub.add_parser(action)
        for name in ("user", "stage", "cache", "keys", "partuuid", "data"):
            r.add_argument("--" + name, default="")
        for name in ("cache-max-age-days", "cache-max-size-bytes", "cache-target-free-bytes", "cache-partial-age-days"):
            r.add_argument("--" + name, type=int)
    sub.add_parser("show")
    sub.add_parser("check-storage")
    g = sub.add_parser("get")
    g.add_argument("key")
    t = sub.add_parser("render-tree")
    t.add_argument("source")
    t.add_argument("destination")
    f = sub.add_parser("render-file")
    f.add_argument("source")
    f.add_argument("destination")
    args = parser.parse_args()
    if args.action in ("resolve", "preflight"):
        policy = {key: value for key, value in (
            ("max_age_days", args.cache_max_age_days), ("max_size_bytes", args.cache_max_size_bytes),
            ("target_free_bytes", args.cache_target_free_bytes), ("partial_age_days", args.cache_partial_age_days)
        ) if value is not None}
        result = resolve(args.user, args.stage, args.cache, args.keys, args.partuuid, args.data, policy)
        validate(result)
        if args.action == "preflight":
            preflight(result)
        else:
            print(json.dumps(result, indent=2))
    else:
        cfg = load_config()
        if args.action == "check-storage":
            check_storage(cfg)
        elif args.action == "show":
            print(json.dumps(cfg, indent=2))
        elif args.action == "get":
            print(cfg[args.key])
        elif args.action == "render-tree":
            render_tree(args.source, args.destination, cfg)
        else:
            render_file(args.source, args.destination, cfg)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, IndexError, OSError, subprocess.SubprocessError) as error:
        sys.exit(f"HOST_SETTINGS_ERROR: {error}")
