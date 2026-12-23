#!/usr/bin/env python3
"""Exercise publication export using isolated candidate metadata."""
import contextlib
import hashlib
import json
import os
import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

exporter = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/export-published-manifests.py"))
export = exporter["export"]
imager = exporter["imager"]
RUN = "20261222T011053Z-v0.7.24-167301"


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.env = patch.dict(os.environ, {"PIB_E2_LOGS_ROOT": str(self.root / "logs"),
                                           "PIB_E2_CANDIDATE_ROOT": str(self.root / "candidate")})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.config = patch.multiple(imager, STATE_FILE=self.root / "index.json",
                                     BUILD_LOCK_FILE=self.root / "lock", publication_lock=contextlib.nullcontext)
        self.config.start()
        self.addCleanup(self.config.stop)
        self.add_run(RUN)

    def add_run(self, run):
        image = self.root / "candidate" / run / "pib.img.zst"
        image.parent.mkdir(parents=True)
        image.write_bytes(b"test image")
        digest = hashlib.sha256(image.read_bytes()).hexdigest()
        artifact = {"path": image.name, "sha256": digest, "size_bytes": image.stat().st_size,
                    "extract_sha256": "b" * 64, "extract_size_bytes": 100}
        provenance = {"run_id": run, "variant": "pib5edu", "software_version": "v0.7.24",
                      "preflight": "PASS", "completed_at": "2026-12-22T00:00:00Z", "artifact": artifact}
        manifest = Path(str(image) + ".manifest.json")
        manifest.write_text(json.dumps(provenance), encoding="utf-8")
        Path(str(manifest) + ".sha256").write_text(hashlib.sha256(manifest.read_bytes()).hexdigest(), encoding="utf-8")
        logs = self.root / "logs" / run
        logs.mkdir(parents=True)
        (logs / "build-pib5edu.status").write_text(
            f"result=PASS\npreflight=PASS\nrun_id={run}\nvariant=pib5edu\nimage={image}\nimage_sha256={digest}\n",
            encoding="utf-8")
        entry = {"url": f"http://192.168.1.1:8765/v/{run}/{image.name}",
                 "image_download_sha256": digest, "image_download_size": image.stat().st_size,
                 "extract_sha256": "b" * 64, "extract_size": 100, "devices": ["pi5-64bit"],
                 "architecture": "armv8", "init_format": "cloudinit-rpi"}
        state = json.loads(imager.STATE_FILE.read_text()) if imager.STATE_FILE.exists() else {"schema_version": 1, "releases": {}}
        state["releases"][run] = {"files": {image.name: str(image)}, "os_list": {"os_list": [entry]}}
        imager.STATE_FILE.write_text(json.dumps(state), encoding="utf-8")

    def test_export(self):
        export("v0.7.24", ["pib5edu"], [], self.root / "out")
        doc = json.loads((self.root / "out/pib5edu-v0.7.24.rpi-imager-manifest").read_text())
        self.assertEqual(doc["os_list"][0]["extract_sha256"], "b" * 64)
        self.assertEqual(doc["os_list"][0]["pib_preflight"], "PASS")

    def test_combined_edu_uses_one_pi5_device(self):
        second = "20261222T011054Z-v0.7.24-167302"
        self.add_run(second)
        state = json.loads(imager.STATE_FILE.read_text())
        state["releases"][second]["os_list"]["os_list"][0]["devices"] = ["pi4-64bit"]
        imager.STATE_FILE.write_text(json.dumps(state), encoding="utf-8")
        image = self.root / "candidate" / second / "pib.img.zst"
        manifest = Path(str(image) + ".manifest.json")
        provenance = json.loads(manifest.read_text())
        provenance["variant"] = "pib4edu"
        manifest.write_text(json.dumps(provenance), encoding="utf-8")
        Path(str(manifest) + ".sha256").write_text(hashlib.sha256(manifest.read_bytes()).hexdigest(), encoding="utf-8")
        logs = self.root / "logs" / second
        (logs / "build-pib5edu.status").rename(logs / "build-pib4edu.status")
        status = logs / "build-pib4edu.status"
        status.write_text(status.read_text().replace("pib5edu", "pib4edu"), encoding="utf-8")
        out = self.root / "out"
        export("v0.7.24", ["pib4edu", "pib5edu"], [second, RUN], out)
        exporter["write_combined"]("v0.7.24", ["pib4edu", "pib5edu"], out)
        doc = json.loads((out / "pib-multi-v0.7.24.rpi-imager-manifest").read_text())
        self.assertEqual(len(doc["os_list"]), 2)
        self.assertEqual(len(doc["imager"]["devices"]), 1)
        self.assertEqual(doc["imager"]["devices"][0]["tags"], ["pi5-64bit"])

    def test_ambiguity_requires_run_id(self):
        self.add_run("20261222T011054Z-v0.7.24-167302")
        with self.assertRaisesRegex(ValueError, "expected one published run"):
            export("v0.7.24", ["pib5edu"], [], self.root / "out")
        export("v0.7.24", ["pib5edu"], [RUN], self.root / "out")

    def test_mismatch_rejected(self):
        state = json.loads(imager.STATE_FILE.read_text())
        state["releases"][RUN]["os_list"]["os_list"][0]["image_download_sha256"] = "c" * 64
        imager.STATE_FILE.write_text(json.dumps(state), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "identity mismatch"):
            export("v0.7.24", ["pib5edu"], [], self.root / "out")
        self.assertFalse((self.root / "out").exists())

    def test_invalid_inputs(self):
        for version, variants, ids in [("main", ["pib5edu"], []), ("v0.7.24", ["pib5edu", "pib5edu"], []),
                                      ("v0.7.24", ["pib5edu"], ["invalid"])]:
            with self.assertRaises(ValueError):
                export(version, variants, ids, self.root / "out")


if __name__ == "__main__":
    unittest.main()
