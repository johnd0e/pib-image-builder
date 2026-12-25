#!/usr/bin/env python3
"""Offline checks for boot-test selection and terminal markers."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

runner = load("boot_runner", "boot-test-run.py")
selector = load("boot_selector", "boot-test-select-image.py")

class BootTests(unittest.TestCase):
    def test_terminal_results(self):
        for result in ("PASS", "FIRSTBOOT_FAILED", "CEREBRA_HTTP_FAILED", "DOCKER_FAILED",
                       "RENAMED_PATH_MISSING", "RENAMED_UNIT_MISSING", "OLD_PATH_PRESENT",
                       "USB_MISSING", "TIMEOUT", "DISK_TIMEOUT", "DIAGNOSTIC_CAPTURED",
                       "DIAGNOSTIC_TIMEOUT"):
            with self.subTest(result=result):
                self.assertTrue(runner.terminal_result(f"noise\nPIB_BOOT_TEST={result}\r\n".encode()))
        self.assertFalse(runner.terminal_result(b"PIB_BOOT_TEST=OBSERVER_STARTED\n"))
        self.assertFalse(runner.terminal_result(b"PIB_BOOT_TEST=PASS_OTHER\n"))

    def test_candidate_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run = "20261221T123456Z-v0.7.24-123"
            directory = root / run
            directory.mkdir()
            image = directory / "pib-v0.7.24-smart-chats-pib5edu.img.zst"
            image.write_bytes(b"test")
            digest = hashlib.sha256(b"test").hexdigest()
            manifest = directory / (image.name + ".manifest.json")
            data = {"run_id": run, "preflight": "PASS", "artifact": {
                "path": image.name, "sha256": digest, "size_bytes": 4,
                "format": "zstd-compressed raw disk image"}}
            def write_manifest():
                manifest.write_text(json.dumps(data))
                manifest.with_name(manifest.name + ".sha256").write_text(
                    hashlib.sha256(manifest.read_bytes()).hexdigest() + "  manifest\n")
            write_manifest()
            self.assertEqual(selector.select(root, run), (image, digest))
            data["run_id"] = "wrong"
            write_manifest()
            with self.assertRaises(ValueError):
                selector.select(root, run)
            data["run_id"] = run
            write_manifest()
            manifest.write_text("{}")
            with self.assertRaises(ValueError):
                selector.select(root, run)

if __name__ == "__main__":
    unittest.main()
