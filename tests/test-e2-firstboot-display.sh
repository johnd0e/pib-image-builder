#!/usr/bin/env bash
set -Eeuo pipefail
repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
python3 - "$repo_root" <<'PYTHON'
import contextlib
import importlib.machinery
import importlib.util
import io
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

loader = importlib.machinery.SourceFileLoader(
    "firstboot_display", str(Path(sys.argv[1]) / "recipe/pib-e2-firstboot-display"))
spec = importlib.util.spec_from_loader(loader.name, loader)
display = importlib.util.module_from_spec(spec)
loader.exec_module(display)

with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    display.STATE = root / "complete"
    display.LOG = root / "log"
    display.MANIFEST = root / "manifest"
    display.LOG.write_text("Loaded image: one\nLoaded image: two\n")
    display.MANIFEST.write_text("one\ntwo\n")
    output = io.StringIO()
    def finish(_seconds):
        display.STATE.touch()
    with patch.object(display.subprocess, "run") as status, \
         patch.object(display.time, "sleep", side_effect=finish), \
         contextlib.redirect_stdout(output):
        status.return_value.returncode = 1
        display.main()
    assert "Imported 2 of 2 images" in output.getvalue()
    assert "PIB ready." in output.getvalue()
print("First-boot display checks passed.")
PYTHON
