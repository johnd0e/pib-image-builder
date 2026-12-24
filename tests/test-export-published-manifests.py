#!/usr/bin/env python3
"""Exercise publication export using isolated candidate metadata."""
import contextlib
import hashlib
import json
import os
import runpy
import socket
import subprocess
import sys
import time
import urllib.request
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

exporter = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/export-published-manifests.py"))
export = exporter["export"]
imager = exporter["imager"]
RUN = "20261222T011053Z-v0.7.24-167301"


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.env = patch.dict(os.environ, {"PIB_IMAGE_LOGS_ROOT": str(self.root / "logs"),
                                           "PIB_IMAGE_CANDIDATE_ROOT": str(self.root / "candidate")})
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

    def test_ignores_built_but_unpublished_variant(self):
        second = "20261222T011054Z-v0.7.24-167302"
        self.add_run(second)
        state = json.loads(imager.STATE_FILE.read_text())
        state["releases"][second]["files"] = {"other.img.zst": "/unused/other.img.zst"}
        imager.STATE_FILE.write_text(json.dumps(state), encoding="utf-8")
        export("v0.7.24", ["pib5edu"], [], self.root / "out")
        document = json.loads((self.root / "out/pib5edu-v0.7.24.rpi-imager-manifest").read_text())
        self.assertIn(RUN, document["os_list"][0]["url"])

    def test_http_storage_rejects_changed_device(self):
        import stat
        from types import SimpleNamespace
        original_stat = os.stat
        device = "/dev/pib-test-device"
        def fake_stat(path, *args, **kwargs):
            if str(path) == device:
                return SimpleNamespace(st_mode=stat.S_IFBLK, st_rdev=-1)
            return original_stat(path, *args, **kwargs)
        with patch.object(imager, "HTTP_STORAGE", (self.root, device)), \
             patch.object(os, "stat", side_effect=fake_stat):
            with self.assertRaisesRegex(SystemExit, "HTTP state storage unavailable"):
                imager.guard_http_storage()

    def test_host_paths(self):
        previous = imager.STATE_FILE
        try:
            with patch.dict(os.environ):
                from types import SimpleNamespace
                with patch("grp.getgrnam", return_value=SimpleNamespace(gr_gid=1234)):
                    exporter["configure_host_paths"]({"group": "builders", "home": str(self.root / "home"),
                                                       "stage_root": str(self.root / "stage"),
                                                       "data_root": str(self.root / "data"),
                                                       "http_state_root": str(self.root / "custom-publications")})
                self.assertEqual(imager.LOCK_GID, 1234)
                self.assertEqual(os.environ["PIB_IMAGE_LOGS_ROOT"], str(self.root / "data/logs"))
                self.assertEqual(imager.STATE_FILE, self.root / "custom-publications/publications.json")
        finally:
            imager.STATE_FILE = previous

    def test_export(self):
        export("v0.7.24", ["pib5edu"], [], self.root / "out")
        doc = json.loads((self.root / "out/pib5edu-v0.7.24.rpi-imager-manifest").read_text())
        self.assertEqual(doc["os_list"][0]["extract_sha256"], "b" * 64)
        self.assertEqual(doc["os_list"][0]["pib_preflight"], "PASS")

    def add_pib4_run(self):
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
        return second

    def test_combined_edu_uses_one_pi5_device(self):
        second = self.add_pib4_run()
        out = self.root / "out"
        export("v0.7.24", ["pib4edu", "pib5edu"], [second, RUN], out)
        exporter["write_combined"]("v0.7.24", ["pib4edu", "pib5edu"], out)
        doc = json.loads((out / "pib-multi-v0.7.24.rpi-imager-manifest").read_text())
        self.assertEqual(len(doc["os_list"]), 2)
        self.assertEqual(len(doc["imager"]["devices"]), 1)
        self.assertEqual(doc["imager"]["devices"][0]["tags"], ["pi5-64bit"])

    def test_publish_combined_and_restore_normal_catalog(self):
        second = self.add_pib4_run()
        before = json.loads(imager.STATE_FILE.read_text())
        response = MagicMock()
        response.__enter__.return_value = response
        response.status = 200
        response.headers = {"Content-Length": str(len(b"test image")), "X-PIB-Catalog-Format": "2"}
        with patch.object(imager.urllib.request, "urlopen", return_value=response):
            imager.publish_combined("v0.7.24", f"{second},{RUN}", "pib4edu,pib5edu")
        state = json.loads(imager.STATE_FILE.read_text())
        self.assertEqual(state["releases"], before["releases"])
        self.assertEqual(state["current_catalog"]["sources"], {"pib4edu": second, "pib5edu": RUN})
        entries = state["current_catalog"]["os_list"]["os_list"]
        self.assertEqual(len(entries), 2)
        self.assertTrue(all(e["devices"] == ["pi5-64bit"] for e in entries))
        self.assertNotIn("current_run_id", state)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        env = dict(os.environ, PIB_IMAGE_HTTP_PORT=str(port), PIB_IMAGE_HTTP_PUBLICATIONS=str(imager.STATE_FILE))
        server = subprocess.Popen([sys.executable, str(Path(imager.__file__)), "serve"], env=env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            base = f"http://127.0.0.1:{port}"
            for attempt in range(50):
                try:
                    with urllib.request.urlopen(base + "/healthz", timeout=1) as http_response:
                        self.assertEqual(http_response.headers["X-PIB-Catalog-Format"], "2")
                    break
                except OSError:
                    if server.poll() is not None or attempt == 49:
                        raise
                    time.sleep(0.1)
            with urllib.request.urlopen(base + "/os-list.json", timeout=2) as http_response:
                self.assertEqual(json.load(http_response)["os_list"], entries)
            for run in (second, RUN):
                with urllib.request.urlopen(base + f"/v/{run}/pib.img.zst", timeout=2) as http_response:
                    self.assertEqual(http_response.read(), b"test image")
        finally:
            server.terminate()
            server.wait(timeout=5)
        with patch.object(imager.urllib.request, "urlopen", return_value=response), \
             patch.object(imager, "private_lan_ip", return_value="192.168.1.1"), \
             patch.object(imager, "same_candidate_identity", return_value=True):
            imager.publish(RUN, "pib5edu")
        restored = json.loads(imager.STATE_FILE.read_text())
        self.assertEqual(restored["current_run_id"], RUN)
        self.assertNotIn("current_catalog", restored)

    def test_publish_uses_nondefault_http_port(self):
        imager.STATE_FILE.write_text(json.dumps({"schema_version": 1, "releases": {}}))
        response = MagicMock()
        response.__enter__.return_value = response
        response.status = 200
        response.headers = {"Content-Length": str(len(b"test image")), "X-PIB-Catalog-Format": "2"}
        with patch.object(imager, "PORT", 9123), \
             patch.object(imager.urllib.request, "urlopen", return_value=response) as probe, \
             patch.object(imager, "private_lan_ip", return_value="192.168.1.1"):
            imager.publish(RUN, "pib5edu")
        probe.assert_called_once_with("http://192.168.1.1:9123/healthz", timeout=3)
        state = json.loads(imager.STATE_FILE.read_text())
        self.assertIn(":9123/", state["releases"][RUN]["os_list"]["os_list"][0]["url"])

    def test_combined_failure_leaves_index_unchanged(self):
        second = self.add_pib4_run()
        before = imager.STATE_FILE.read_bytes()
        with patch.object(imager.urllib.request, "urlopen", side_effect=OSError("offline")):
            with self.assertRaises(SystemExit):
                imager.publish_combined("v0.7.24", f"{second},{RUN}", "pib4edu,pib5edu")
        self.assertEqual(imager.STATE_FILE.read_bytes(), before)
        with self.assertRaises(SystemExit):
            imager.publish_combined("v0.7.25", f"{second},{RUN}", "pib4edu,pib5edu")
        self.assertEqual(imager.STATE_FILE.read_bytes(), before)

    def test_combined_requires_updated_http_service(self):
        second = self.add_pib4_run()
        before = imager.STATE_FILE.read_bytes()
        response = MagicMock()
        response.__enter__.return_value = response
        response.status = 200
        response.headers = {}
        with patch.object(imager.urllib.request, "urlopen", return_value=response):
            with self.assertRaisesRegex(SystemExit, "restart the updated"):
                imager.publish_combined("v0.7.24", f"{second},{RUN}", "pib4edu,pib5edu")
        self.assertEqual(imager.STATE_FILE.read_bytes(), before)
    def test_combined_ambiguous_source_rejected(self):
        second = "20261222T011054Z-v0.7.24-167302"
        self.add_run(second)
        before = imager.STATE_FILE.read_bytes()
        with self.assertRaises(SystemExit):
            imager.publish_combined("v0.7.24", f"{second},{RUN}", "pib5edu")
        self.assertEqual(imager.STATE_FILE.read_bytes(), before)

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
