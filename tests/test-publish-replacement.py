"""Exercise explicit release asset replacement without GitHub access."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("publisher", ROOT / "scripts/publish-release-manifest.py")
publisher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publisher)


class ReplacementTests(unittest.TestCase):
    def run_case(self, replace, upload_ok, digest_ok=True):
        events = []
        name = "pib5edu-v1.2.3.rpi-imager-manifest"
        release = {"draft": False, "prerelease": False, "tag_name": "v1.2.3",
                   "upload_url": "https://example.test/upload{?name}",
                   "assets": [{"id": 42, "name": name}]}
        def request(method, url, token, data=None, content_type=None):
            events.append((method, json.loads(data)["name"] if method == "PATCH" else None))
            if method == "GET":
                return 200, release
            if method == "PATCH":
                release["assets"][0]["name"] = json.loads(data)["name"]
                return 200, release["assets"][0]
            if method == "POST":
                if not upload_ok:
                    return 500, "failed"
                asset = {"id": 43, "name": name, "state": "uploaded", "size": len(data),
                         "digest": "sha256:" + (hashlib.sha256(data).hexdigest() if digest_ok else "0" * 64)}
                release["assets"].append(asset)
                return 201, asset
            return 204, None
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / name
            path.write_text(json.dumps({"imager": {"devices": [{"tags": ["pi5-64bit"]}]},
                "os_list": [{"name": "PIB — v1.2.3", "description": "PIB image",
                    "pib_preflight": "PASS", "init_format": "cloudinit-rpi",
                    "url": "http://192.168.1.1/pib-v1.2.3-smart-chats-pib5edu.img.zst", "image_download_size": 1,
                    "extract_size": 2, "image_download_sha256": "a" * 64,
                    "extract_sha256": "b" * 64}]}), encoding="utf-8")
            env = {"GITHUB_REPOSITORY": "owner/repo", "GITHUB_TOKEN": "fixture",
                   "PIB_EXPECTED_VARIANTS": "pib5edu",
                   "PIB_REPLACE_MANIFEST": str(replace).lower()}
            with patch.dict(os.environ, env), patch.object(sys, "argv", ["publisher", "v1.2.3", str(path)]), patch.object(publisher, "request", request):
                try:
                    publisher.main()
                    result = True
                except SystemExit:
                    result = False
        return result, events, name

    def test_variant_selection(self):
        images = [{"url": "http://host/pib-v1-smart-chats-" + v + ".img.zst"}
                  for v in ("pib4edu", "pib5edu")]
        publisher.validate_selection(images, "pib4edu,pib5edu")
        for selection in ("pib5edu", "pib4edu,pib4edu", "pib5advanced"):
            with self.assertRaises(SystemExit):
                publisher.validate_selection(images, selection)

    def test_bad_digest_preserves_backup(self):
        result, events, _ = self.run_case(True, True, digest_ok=False)
        self.assertFalse(result)
        self.assertEqual([x[0] for x in events], ["GET", "PATCH", "POST", "GET"])

    def test_refuses_without_opt_in(self):
        result, events, _ = self.run_case(False, True)
        self.assertFalse(result)
        self.assertEqual([x[0] for x in events], ["GET"])

    def test_replaces_and_removes_backup(self):
        result, events, name = self.run_case(True, True)
        self.assertTrue(result)
        self.assertEqual([x[0] for x in events], ["GET", "PATCH", "POST", "GET", "DELETE"])
        self.assertTrue(events[1][1].startswith(name + ".backup-"))

    def test_restores_on_upload_failure(self):
        result, events, name = self.run_case(True, False)
        self.assertFalse(result)
        self.assertEqual([x[0] for x in events], ["GET", "PATCH", "POST", "PATCH"])
        self.assertEqual(events[-1][1], name)


if __name__ == "__main__":
    unittest.main()
