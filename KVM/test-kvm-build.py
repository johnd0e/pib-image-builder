#!/usr/bin/env python3
"""Local tests for the KVM transfer boundary; no VM or privileges required."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import socket
import tarfile
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "KVM" / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


host = load("kvm_host", "kvm-build.py")
guest = load("kvm_guest", "kvm-guest.py")


def sha(data):
    return hashlib.sha256(data).hexdigest()


class TransferTests(unittest.TestCase):
    def exchange(self, header, data, limit):
        a, b = socket.socketpair()
        def write():
            try:
                a.sendall(json.dumps(header).encode() + b"\n" + data)
            finally:
                a.close()
        thread = threading.Thread(target=write)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as tmp, b:
                dest = Path(tmp) / "quarantine"
                result, names = host.receive(b, dest, limit)
                return result, names, {p.name: p.read_bytes() for p in dest.iterdir()}
        finally:
            thread.join()

    def test_transfer_deadline_even_with_continuous_input(self):
        sender, receiver = socket.socketpair()
        stop = threading.Event()
        def trickle():
            try:
                while not stop.wait(0.02):
                    sender.sendall(b"x")
            except OSError:
                pass
            finally:
                sender.close()
        thread = threading.Thread(target=trickle)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as tmp, receiver:
                with self.assertRaises((TimeoutError, ValueError)):
                    host.receive(receiver, Path(tmp) / "quarantine", 100, time.monotonic() + 0.15)
        finally:
            stop.set()
            thread.join()

    def test_roundtrip(self):
        data = b"sample"
        header = {"result": "FAIL", "files": [
            {"name": "matrix.log", "size": len(data), "sha256": sha(data)}]}
        result, names, files = self.exchange(header, data, 100)
        self.assertEqual((result, names, files), ("FAIL", {"matrix.log"}, {"matrix.log": data}))

    def test_rejects_bad_names_hash_and_size(self):
        for name, size, checksum, limit in [
            ("../escape", 1, sha(b"x"), 10),
            ("matrix.log", 1, sha(b"y"), 10),
            ("matrix.log", 1, sha(b"x"), 0),
        ]:
            with self.subTest(name=name, checksum=checksum, limit=limit):
                with self.assertRaises(ValueError):
                    self.exchange({"result": "PASS", "files": [
                        {"name": name, "size": size, "sha256": checksum}]}, b"x", limit)

    def test_rejects_archive_traversal_and_links(self):
        for name, kind in [("../escape", tarfile.REGTYPE), ("run/link", tarfile.SYMTYPE)]:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                archive = Path(tmp) / "input.tar"
                with tarfile.open(archive, "w") as tar:
                    entry = tarfile.TarInfo(name)
                    entry.type = kind
                    entry.linkname = "/etc/passwd"
                    tar.addfile(entry, io.BytesIO())
                with self.assertRaises(ValueError):
                    guest.unpack(archive, Path(tmp) / "input")

    def test_version_request_exports_cache_only_when_requested(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            recipe = root / "recipe"
            recipe.mkdir()
            (recipe / "worker").write_text("fixture")
            password, keys = root / "password", root / "keys"
            password.write_text("fixture")
            keys.write_text("fixture")
            for enabled in (False, True):
                archive = root / f"input-{enabled}.tar"
                with patch.object(host, "add_cache") as add_cache:
                    host.pack_version_input(archive, recipe, password, keys, "v1.2.3", "pib5edu",
                                            False, object() if enabled else None)
                    self.assertEqual(add_cache.called, enabled)
                with tarfile.open(archive) as tar:
                    request = json.load(tar.extractfile("request.json"))
                    self.assertEqual(request["export_cache"], enabled)

    def test_guest_worker_uses_provisioned_identity(self):
        worker = (ROOT / "recipe/pib-build-worker").read_text()
        env = guest.worker_environment(worker, "/dev/nvme1n1p3", "1234-03")
        self.assertEqual(env["PIB_IMAGE_EXPECTED_ROOT_DEVICE"], "/dev/nvme1n1p3")
        self.assertEqual(env["PIB_IMAGE_EXPECTED_ROOT_PARTUUID"], "1234-03")
        with self.assertRaises(ValueError):
            guest.worker_environment(worker, "/dev/sda1", "1234-03")
        with self.assertRaises(ValueError):
            guest.worker_environment(worker, "/dev/nvme1n1p3", "invalid")
        with self.assertRaises(ValueError):
            guest.worker_environment(worker.replace("/home/pib/pib-image-stage", "/srv/stage"),
                                     "/dev/nvme1n1p3", "1234-03")

    def test_pack_rejects_unprepared_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run = root / "20261221T130340Z-v0.7.23-88196"
            run.mkdir()
            (run / "build-lock.json").write_text(json.dumps({"state": "sources-resolved"}))
            with self.assertRaises(ValueError):
                host.pack_input(root / "input.tar", run, root / "password", root / "keys", "pib5edu")

    def test_promotion_checks_identity_and_rewrites_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            q = root / "quarantine"
            q.mkdir()
            run = "20261221T130340Z-v0.7.23-88196"
            lock = {"run_id": run, "software_version": "v0.7.23", "smart_chats": "enabled",
                    "sources": {"pib-backend": {"commit": "a" * 40}, "cerebra": {"commit": "b" * 40}}}
            image = b"compressed"
            name = "pib-v0.7.23-smart-chats-pib5edu.img.zst"
            manifest = {"run_id": run, "variant": "pib5edu", "software_version": "v0.7.23",
                        "smart_chats": "enabled", "build_lock_sha256": "c" * 64, "preflight": "PASS",
                        "source_commits": {"pib-backend": "a" * 40, "cerebra": "b" * 40},
                        "artifact": {"path": name, "sha256": sha(image), "size_bytes": len(image)}}
            (q / "build-lock.json").write_text(json.dumps(lock))
            (q / "image.img.zst").write_bytes(image)
            (q / "manifest.json").write_text(json.dumps(manifest))
            (q / "status").write_text(f"result=PASS\nrun_id={run}\nvariant=pib5edu\npreflight=PASS\nimage_sha256={sha(image)}\n")
            for name_log in ("matrix.log", "build.log"):
                (q / name_log).write_text("ok")
            with patch.object(host, "verify_raw") as verify:
                dest = host.promote(q, root / "results", lock, "c" * 64, "pib5edu")
                verify.assert_called_once()
            self.assertEqual(dest.read_bytes(), image)
            self.assertIn(f"image={dest}", (root / "results" / "logs" / run / "build-pib5edu.status").read_text())


if __name__ == "__main__":
    unittest.main()
