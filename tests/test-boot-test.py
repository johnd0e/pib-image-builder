#!/usr/bin/env python3
"""Offline checks for boot-test selection, result markers and job ownership."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

runner = load("boot_runner", "boot-test-run.py")
selector = load("boot_selector", "boot-test-select-image.py")
from boot_test_common import job_lock, remove_work_files

class BootTests(unittest.TestCase):
    def test_terminal_results(self):
        for result in ("PASS", "FIRSTBOOT_FAILED", "CEREBRA_HTTP_FAILED", "DOCKER_FAILED",
                       "CONTAINERS_MISSING", "RENAMED_PATH_MISSING", "RENAMED_UNIT_MISSING",
                       "OLD_PATH_PRESENT", "USB_MISSING", "TIMEOUT", "DISK_TIMEOUT",
                       "DIAGNOSTIC_CAPTURED", "DIAGNOSTIC_TIMEOUT"):
            with self.subTest(result=result):
                self.assertTrue(runner.terminal_result(f"noise\nPIB_BOOT_TEST={result}\r\n".encode()))
        self.assertFalse(runner.terminal_result(b"PIB_BOOT_TEST=OBSERVER_STARTED\n"))
        self.assertFalse(runner.terminal_result(b"PIB_BOOT_TEST=PASS_OTHER\n"))

    def test_private_console_blocks(self):
        console = runner.ConsoleLines()
        public = console.feed(b"PIB_BOOT_PRIVATE_LOG_BEG")
        public += console.feed(b"IN\r\nPIB_BOOT_TEST=PASS\nPIB_BOOT_PROGRESS=bad\nSTATE secret\n")
        self.assertEqual(public, [])
        self.assertEqual(console.markers, [])
        self.assertEqual(console.diagnostics, [])
        public = console.feed(b"PIB_BOOT_PRIVATE_LOG_END\nPIB_BOOT_TEST=PASS\nSTATE public", final=True)
        self.assertEqual(console.markers, ["PIB_BOOT_TEST=PASS"])
        self.assertEqual(console.diagnostics, ["STATE public"])
        self.assertIn(b"PIB_BOOT_TEST=PASS", public)
        public = console.feed(b"PIB_BOOT_PRIVATE_LOG_BEGIN\nPIB_BOOT_PRIVATE_LINE PIB_BOOT_PRIVATE_LOG_END\n"
                              b"PIB_BOOT_PRIVATE_LINE PIB_BOOT_TEST=FAIL\nPIB_BOOT_PRIVATE_LOG_END\n")
        self.assertEqual(public, [])
        self.assertEqual(console.markers, ["PIB_BOOT_TEST=PASS"])
        self.assertEqual(runner.guest_deadline(100, None), 100)
        self.assertEqual(runner.guest_deadline(100, 99), 99 + runner.GUEST_SHUTDOWN_SECONDS)
        self.assertGreaterEqual(runner.guest_deadline(100, 99), 159)

    @unittest.skipUnless(sys.platform == "linux", "Linux proc required")
    def test_cleanup_rejects_active_job_with_noncanonical_parent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "side").mkdir()
            parent = root / "parent"
            parent.mkdir(mode=0o700)
            job = parent / "123-1"
            job.mkdir(mode=0o700)
            (job / "base.raw").write_bytes(b"data")
            proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", str(job)])
            try:
                result = subprocess.run([sys.executable, str(ROOT / "scripts/boot-test-cleanup.py"),
                                         "123-1", "--job-parent", str(root / "side/../parent")],
                                        capture_output=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(b"Boot-test process still uses the job", result.stderr)
                self.assertTrue((job / "base.raw").exists())
            finally:
                proc.terminate()
                proc.wait()

    @unittest.skipUnless(sys.platform == "linux", "Linux proc required")
    def test_cleanup_allows_sibling_job(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            job = root / "123-1"
            job.mkdir(mode=0o700)
            (job / "base.raw").write_bytes(b"data")
            proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)",
                                     str(root / "123-10")])
            try:
                result = subprocess.run([sys.executable, str(ROOT / "scripts/boot-test-cleanup.py"),
                                         "123-1", "--job-parent", str(root)], capture_output=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertFalse((job / "base.raw").exists())
            finally:
                proc.terminate()
                proc.wait()

    def test_select_variant_and_validate_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run = "20261221T123456Z-v0.7.24-123"
            directory = root / run
            directory.mkdir()
            manifests = {}
            for variant in ("pib4edu", "pib5edu"):
                image = directory / f"pib-v0.7.24-smart-chats-{variant}.img.zst"
                image.write_bytes(variant.encode())
                digest = hashlib.sha256(image.read_bytes()).hexdigest()
                manifest = directory / (image.name + ".manifest.json")
                data = {"run_id": run, "variant": variant, "preflight": "PASS", "artifact": {
                    "path": image.name, "sha256": digest, "size_bytes": image.stat().st_size,
                    "format": "zstd-compressed raw disk image"}}
                def write_manifest(manifest=manifest, data=data):
                    manifest.write_text(json.dumps(data))
                    manifest.with_name(manifest.name + ".sha256").write_text(
                        hashlib.sha256(manifest.read_bytes()).hexdigest() + "  manifest\n")
                write_manifest()
                manifests[variant] = (image, digest, manifest, data, write_manifest)
            for variant, (image, digest, *_rest) in manifests.items():
                self.assertEqual(selector.select(root, run, variant), (image, digest))
            with self.assertRaises(ValueError):
                selector.select(root, run, "unknown")
            image, digest, manifest, data, write_manifest = manifests["pib5edu"]
            data["variant"] = "pib4edu"
            write_manifest()
            with self.assertRaises(ValueError):
                selector.select(root, run, "pib5edu")
            data["variant"] = "pib5edu"
            write_manifest()
            manifest.write_text("{}")
            with self.assertRaises(ValueError):
                selector.select(root, run, "pib5edu")

    def test_guest_result(self):
        runner.check_guest_result(0, False, ["PIB_BOOT_TEST=PASS"], False)
        runner.check_guest_result(0, False, ["PIB_BOOT_TEST=DIAGNOSTIC_CAPTURED"], True)
        for code, forced, markers, diagnostic in (
            (1, False, ["PIB_BOOT_TEST=PASS"], False),
            (0, True, ["PIB_BOOT_TEST=PASS"], False),
            (0, False, ["PIB_BOOT_TEST=DIAGNOSTIC_CAPTURED"], False),
            (0, False, [], False),
        ):
            with self.assertRaises(ValueError):
                runner.check_guest_result(code, forced, markers, diagnostic)

    @unittest.skipUnless(sys.platform == "linux", "Linux flock required")
    def test_job_lock_and_cleanup(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = Path(tmp)
            (job / "base.raw").write_bytes(b"data")
            with job_lock(job):
                with self.assertRaises(ValueError):
                    with job_lock(job):
                        pass
            (job / "kit").symlink_to(job / "missing")
            with self.assertRaises(ValueError):
                remove_work_files(job)
            self.assertTrue((job / "base.raw").exists())
            (job / "kit").unlink()
            with job_lock(job):
                remove_work_files(job)
            self.assertFalse((job / "base.raw").exists())

if __name__ == "__main__":
    unittest.main()
