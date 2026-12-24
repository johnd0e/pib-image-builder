import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

if sys.platform != "win32":
    spec = importlib.util.spec_from_file_location(
        "cleanup", Path(__file__).resolve().parents[1] / "scripts/cleanup-obsolete-builds.py")
    cleanup = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cleanup)


@unittest.skipIf(sys.platform == "win32", "Linux flock is required")
class CleanupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.stage, self.data, self.home = (base / x for x in ("stage", "data", "home"))
        self.keep = "20261223T131241Z-v0.7.24-314046"
        self.old = "20261222T144602Z-v0.7.24-267575"
        for path in (self.stage / "runs", self.stage / "releases", self.data / "candidate",
                     self.data / "work", self.data / "logs", self.home):
            path.mkdir(parents=True)
        for run in (self.keep, self.old):
            for root in (self.stage / "runs", self.data / "candidate", self.data / "work", self.data / "logs"):
                (root / run).mkdir()
        (self.data / "logs" / self.keep / "matrix.status").write_text(f"result=PASS\nrun_id={self.keep}\n")
        image = self.data / "candidate" / self.keep / "image.img.zst"
        image.write_bytes(b"image")
        self.index = base / "custom-publications/publications.json"
        self.index.parent.mkdir(parents=True)
        self.index.write_text(json.dumps({"current_run_id": self.keep, "releases": {
            self.keep: {"files": {image.name: str(image)}}, self.old: {"files": {}}}}))
        self.lock = base / "build.lock"
        self.lock.touch()
        (self.stage / ".recipe-stage.lock").touch()
        self.settings = {"root_device": "/dev/test", "root_partuuid": "abcd-01",
                         "stage_root": str(self.stage), "data_root": str(self.data), "home": str(self.home),
                         "http_state_root": str(self.index.parent)}

    def invoke(self, apply=False):
        args = ["cleanup", "--keep-run-id", self.keep, "--expected-root-partuuid", "abcd-01"]
        if apply:
            args.append("--apply")
        def command(cmd, **kwargs):
            return "/dev/test\n" if cmd[0] == "findmnt" else "abcd-01\n"
        with patch.object(cleanup, "mounted_paths", return_value=[]), \
             patch.object(cleanup, "setting", side_effect=self.settings.__getitem__), \
             patch.object(cleanup, "BUILD_LOCK", self.lock), \
             patch.object(cleanup.os, "geteuid", return_value=0), \
             patch.object(cleanup.subprocess, "run"), \
             patch.object(cleanup.subprocess, "check_output", side_effect=command), \
             patch.object(sys, "argv", args):
            cleanup.main()

    def test_plan_and_apply_preserve_replacement(self):
        self.invoke()
        self.assertTrue((self.stage / "runs" / self.old).exists())
        self.invoke(True)
        self.assertFalse((self.stage / "runs" / self.old).exists())
        self.assertTrue((self.stage / "runs" / self.keep).exists())
        self.assertEqual(list(json.loads(self.index.read_text())["releases"]), [self.keep])

    def test_newer_runs_are_preserved(self):
        newer = "20261224T131241Z-v0.7.25-314047"
        for root in (self.stage / "runs", self.data / "candidate", self.data / "work", self.data / "logs"):
            (root / newer).mkdir()
        index = json.loads(self.index.read_text())
        index["releases"][newer] = {"files": {}}
        self.index.write_text(json.dumps(index))
        self.invoke(True)
        for root in (self.stage / "runs", self.data / "candidate", self.data / "work", self.data / "logs"):
            self.assertTrue((root / newer).exists())
        self.assertIn(newer, json.loads(self.index.read_text())["releases"])
    def test_combined_catalog_preserves_all_source_runs(self):
        image = self.data / "candidate" / self.old / "old.img.zst"
        image.write_bytes(b"old image")
        index = json.loads(self.index.read_text())
        index.pop("current_run_id")
        index["releases"][self.old] = {"files": {image.name: str(image)}}
        index["current_catalog"] = {"sources": {"pib4edu": self.old, "pib5edu": self.keep}}
        self.index.write_text(json.dumps(index))
        self.invoke(True)
        self.assertTrue(image.is_file())
        for root in (self.stage / "runs", self.data / "candidate", self.data / "work", self.data / "logs"):
            self.assertTrue((root / self.old).exists())
        self.assertIn(self.old, json.loads(self.index.read_text())["releases"])

    def test_nested_mount_refused(self):
        target = self.stage / "runs" / self.old
        with patch.object(cleanup, "mounted_paths", return_value=[target / "nested"]):
            with self.assertRaises(SystemExit):
                cleanup.safe_entry(target, target.parent)
    def test_unpublished_replacement_refused(self):
        index = json.loads(self.index.read_text())
        index["current_run_id"] = self.old
        self.index.write_text(json.dumps(index))
        with self.assertRaises(SystemExit):
            self.invoke(True)
        self.assertTrue((self.stage / "runs" / self.old).exists())


if __name__ == "__main__":
    unittest.main()
