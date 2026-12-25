#!/usr/bin/env python3
"""Nonprivileged checks for guarded COW validation and teardown."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

path = Path(__file__).resolve().parents[1] / "recipe/pib-cow-variant.py"
spec = importlib.util.spec_from_file_location("cow", path)
cow = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cow)


class CowTests(unittest.TestCase):
    def test_namespace_rejects_host(self):
        with patch.object(cow.os, "geteuid", return_value=1000):
            with self.assertRaises(RuntimeError):
                cow.require_namespace()

    def test_health_rejects_overflow_and_size_change(self):
        for status, size in (("0 10 snapshot Invalid", "512"),
                             ("0 10 snapshot 10/10 1", "512"),
                             ("0 10 snapshot 1/10 1", "1024")):
            with patch.object(cow, "run", side_effect=[status, size]):
                with self.assertRaises(RuntimeError):
                    cow.healthy("a" * 32, 512)

    def test_health_accepts_expected_geometry(self):
        with patch.object(cow, "run", side_effect=["0 10 snapshot 1/10 1", "512"]):
            cow.healthy("a" * 32, 512)

    def test_cleanup_order_and_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            seed = Path(directory) / "seed"
            seed.write_bytes(b"x" * 512)
            snapshot = cow.Snapshot(seed, Path(directory))
            snapshot.maps = [["base", "id"], ["part", "part-id"]]
            snapshot.loops = [["/dev/loop1", str(seed), True]]
            calls = []
            def run(*args):
                calls.append(args)
                if args[:2] == ("dmsetup", "info"):
                    return "part-id" if args[-1] == "part" else "id"
                if args[:2] == ("losetup", "-n"):
                    return str(seed)
                if args[:2] == ("blockdev", "--getro"):
                    return "1"
                return ""
            with patch.object(cow, "run", side_effect=run):
                snapshot.cleanup()
            removes = [c for c in calls if c[:2] == ("dmsetup", "remove")]
            self.assertEqual(removes, [("dmsetup", "remove", "part"), ("dmsetup", "remove", "base")])
            self.assertEqual(calls[-1], ("losetup", "--detach", "/dev/loop1"))
            self.assertFalse(snapshot.work.exists())

    def test_cleanup_preserves_state_on_identity_mismatch(self):
        with tempfile.TemporaryDirectory() as directory:
            seed = Path(directory) / "seed"
            seed.write_bytes(b"x" * 512)
            snapshot = cow.Snapshot(seed, Path(directory))
            snapshot.maps = [["base", "id"]]
            with patch.object(cow, "run", return_value="other") as run:
                with self.assertRaises(RuntimeError):
                    snapshot.cleanup()
            self.assertTrue(snapshot.work.exists())
            self.assertEqual(run.call_count, 1)


if __name__ == "__main__":
    unittest.main()
