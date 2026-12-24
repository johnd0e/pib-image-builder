#!/usr/bin/env bash
set -Eeuo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
python3 - "$root" <<'PY'
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(sys.argv[1])
run = "20261211T150000Z-v0.7.20-12345"
with tempfile.TemporaryDirectory() as tmp:
    base = Path(tmp)
    runs, logs, candidates, output = (base / n for n in ("runs", "logs", "candidates", "output"))
    for directory in (runs / run, logs / run, candidates / run, output):
        directory.mkdir(parents=True)
    (runs / run / "build-lock.json").write_text(json.dumps({
        "state": "prepared", "run_id": run, "software_version": "v0.7.20",
        "variants": ["pib4edu", "pib5edu"],
    }))
    (logs / run / "matrix.status").write_text(f"result=PASS\nrun_id={run}\n")
    import hashlib
    for variant in ("pib4edu", "pib5edu"):
        image = candidates / run / f"{variant}.img.zst"
        image.write_bytes(variant.encode())
        sha = hashlib.sha256(image.read_bytes()).hexdigest()
        Path(f"{image}.sha256").write_text(f"{sha}  {image.name}\n")
        Path(f"{image}.manifest.json").write_text(json.dumps({
            "run_id": run, "variant": variant, "software_version": "v0.7.20",
            "preflight": "PASS", "completed_at": "2026-12-11T15:00:00Z",
            "artifact": {"path": image.name, "sha256": sha, "size_bytes": image.stat().st_size,
                         "extract_sha256": "a" * 64, "extract_size_bytes": 4096},
        }))
        manifest_path = Path(f"{image}.manifest.json")
        Path(f"{manifest_path}.sha256").write_text(hashlib.sha256(manifest_path.read_bytes()).hexdigest() + "\n")
        (logs / run / f"build-{variant}.status").write_text(
            f"result=PASS\npreflight=PASS\nrun_id={run}\nvariant={variant}\nimage={image}\nimage_sha256={sha}\n")
    env = dict(os.environ, PIB_IMAGE_RUNS_ROOT=str(runs), PIB_IMAGE_LOGS_ROOT=str(logs),
               PIB_IMAGE_CANDIDATE_ROOT=str(candidates), RUNNER_TEMP=str(output),
               PIB_IMAGE_IMAGER_BASE_URL="http://192.168.1.78:8765", GITHUB_OUTPUT="")
    generator = [sys.executable, str(root / "scripts/create-release-manifest.py"), run]
    for selection in ("pib4edu,pib5edu", "all"):
        subprocess.run([*generator, selection], env=env, check=True)
        manifest = json.loads((output / "pib-multi-v0.7.20.rpi-imager-manifest").read_text())
        assert [x["name"] for x in manifest["os_list"]] == [
            "PIB — PIB 4 Edu — v0.7.20", "PIB — Raspberry Pi 5 Edu — v0.7.20"]
        assert all(x["devices"] == ["pi5-64bit"] for x in manifest["os_list"])
    for selection in ("pib4edu,pib4edu", "pib4edu,pib5advanced", "pib4edu,"):
        assert subprocess.run([*generator, selection], env=env, capture_output=True).returncode != 0
    os.environ.update({k: env[k] for k in ("PIB_IMAGE_RUNS_ROOT", "PIB_IMAGE_LOGS_ROOT", "PIB_IMAGE_CANDIDATE_ROOT")})
    loader = importlib.machinery.SourceFileLoader("imager", str(root / "recipe/pib-image-http-server"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    assert list(module.selected_images(run, "pib4edu,pib5edu")) == ["pib4edu", "pib5edu"]
    assert set(module.selected_images(run, "all")) == {"pib4edu", "pib5edu"}
    from unittest.mock import patch
    from contextlib import nullcontext
    state = base / "publications.json"
    previous = {"schema_version": 1, "current_run_id": "old",
                "releases": {"old": {"os_list": {"os_list": []}, "files": {}}}}
    state.write_text(json.dumps(previous))
    module.STATE_FILE = state
    status = logs / run / "build-pib4edu.status"
    saved = status.read_bytes()
    status.unlink()
    class Health:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *args): return False
    with patch.object(module, "publication_lock", side_effect=nullcontext), \
         patch.object(module, "private_lan_ip", return_value="192.168.1.78"), \
         patch.object(module.urllib.request, "urlopen", return_value=Health()):
        before = state.read_bytes()
        try:
            module.publish(run, "pib4edu,pib5edu")
        except SystemExit:
            pass
        else:
            raise AssertionError("incomplete set was published")
        assert state.read_bytes() == before
        status.write_bytes(saved)
        module.publish(run, "pib4edu,pib5edu")
    published = json.loads(state.read_text())
    assert published["current_run_id"] == run
    assert published["releases"]["old"] == previous["releases"]["old"]
    assert len(published["releases"][run]["os_list"]["os_list"]) == 2

print("E2 multi-image selection and manifest checks passed.")
PY
