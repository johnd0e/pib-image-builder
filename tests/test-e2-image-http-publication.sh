#!/usr/bin/env bash
set -Eeuo pipefail

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
python3 - "$repo_root/recipe/pib-e2-ci-image-http-server" <<'PY'
import copy
import importlib.machinery
import importlib.util
import json
import sys
import tempfile
from pathlib import Path

script = sys.argv[1]
source = Path(script).read_text(encoding="utf-8")
assert "with publication_lock():" in source, "publication index writes must be serialized with candidate cleanup"
assert 'BUILD_LOCK_FILE = Path("/run/lock/pib-build-e2-image.lock")' in source
loader = importlib.machinery.SourceFileLoader("imager", script)
spec = importlib.util.spec_from_loader(loader.name, loader)
module = importlib.util.module_from_spec(spec)
loader.exec_module(module)

old = {
    "files": {"image.img.zst": "/candidate/run/image.img.zst"},
    "os_list": {"os_list": [{
        "url": "http://192.168.1.78:8765/v/run/image.img.zst",
        "icon": "http://192.168.1.78:8765/v/run/pib-e2-icon.svg",
        "image_download_sha256": "a" * 64,
        "image_download_size": 100,
        "extract_sha256": "b" * 64,
        "extract_size": 200,
        "devices": ["pi5-64bit"],
        "architecture": "armv8",
        "init_format": "cloudinit-rpi",
        "name": "Old display name",
        "description": "Old display description",
    }]},
}
new = copy.deepcopy(old)
new["os_list"]["os_list"][0]["name"] = "Updated display name"
new["os_list"]["os_list"][0]["description"] = "Updated display description"
assert module.same_candidate_identity(old, new), "display metadata refresh should be allowed for the same image"
assert new["os_list"]["os_list"][0]["init_format"] == "cloudinit-rpi", "Trixie Imager entries must use Raspberry Pi cloud-init customisation"

with tempfile.TemporaryDirectory() as temporary:
    image = Path(temporary) / "pib-v0.7.20-pib5edu.img.zst"
    image.write_bytes(b"compressed image")
    Path(f"{image}.manifest.json").write_text(json.dumps({
        "software_version": "v0.7.20",
        "smart_chats": "enabled",
        "completed_at": "2026-12-11T15:00:00Z",
        "artifact": {"size_bytes": 100, "sha256": "a" * 64},
    }), encoding="utf-8")
    generated = module.make_os_list(
        "20261211T150000Z-v0.7.20-12345",
        {"pib5edu": image},
        "http://192.168.1.78:8765",
        {"pib5edu": ("b" * 64, 200)},
    )
    entry, = generated["os_list"]
    assert entry["devices"] == ["pi5-64bit"]
    assert entry["init_format"] == "cloudinit-rpi"

for path, value in (
    (("files", "image.img.zst"), "/candidate/other/image.img.zst"),
    (("os_list", "os_list", 0, "url"), "http://192.168.1.79:8765/v/run/image.img.zst"),
    (("os_list", "os_list", 0, "image_download_sha256"), "c" * 64),
    (("os_list", "os_list", 0, "image_download_size"), 101),
    (("os_list", "os_list", 0, "extract_sha256"), "d" * 64),
    (("os_list", "os_list", 0, "extract_size"), 201),
    (("os_list", "os_list", 0, "devices"), ["pi4-64bit"]),
    (("os_list", "os_list", 0, "architecture"), "armv7"),
):
    changed = copy.deepcopy(new)
    target = changed
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    assert not module.same_candidate_identity(old, changed), f"identity change was accepted: {path}"

assert not module.same_candidate_identity(old, None), "malformed previous publication must be rejected"
print("E2 Imager publication identity checks passed.")
PY
