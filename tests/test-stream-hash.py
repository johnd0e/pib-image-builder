#!/usr/bin/env python3
"""Exercise the actual stream filters and Base OS acquisition on Linux."""
import hashlib
import json
import lzma
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
RECIPE = ROOT / "recipe"
HELPER = RECIPE / "pib_hash_image_stream.py"
AVAILABLE = sys.platform == "linux" and all(shutil.which(x) for x in
                                          ("bash", "xz", "zstd", "flock", "sha256sum", "realpath"))


def sha(data):
    return hashlib.sha256(data).hexdigest()


@unittest.skipUnless(AVAILABLE, "requires Linux, Bash, xz, zstd and core utilities")
class StreamTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def filter(self, data, size, output=None):
        result = self.root / "result.json"
        command = [sys.executable, str(HELPER), "--expected-size", str(size), "--result", str(result)]
        return subprocess.run(command, input=data, stdout=output or subprocess.PIPE, stderr=subprocess.PIPE), result

    def test_filter_bounds_and_write_failure(self):
        data = bytes(range(256)) * 10000
        process, result = self.filter(data, len(data))
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(process.stdout, data)
        self.assertEqual(json.loads(result.read_text()), {"size_bytes": len(data), "sha256": sha(data)})
        result.unlink()
        for size in (len(data) - 1, len(data) + 1):
            process, result = self.filter(data, size)
            self.assertNotEqual(process.returncode, 0)
            self.assertLessEqual(len(process.stdout), size)
            self.assertFalse(result.exists())
        with open("/dev/full", "wb") as full:
            process, result = self.filter(data, len(data), full)
        self.assertNotEqual(process.returncode, 0)
        self.assertFalse(result.exists())

    def test_interrupted_filter_and_result_failure(self):
        result = self.root / "result.json"
        process = subprocess.Popen([sys.executable, str(HELPER), "--result", str(result)],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        process.terminate()
        process.communicate(timeout=10)
        self.assertNotEqual(process.returncode, 0)
        self.assertFalse(result.exists())
        process = subprocess.run([sys.executable, str(HELPER), "--result",
                                  str(self.root / "missing/result.json")],
                                 input=b"data", capture_output=True)
        self.assertNotEqual(process.returncode, 0)

    def test_zstd_failure_propagates(self):
        raw = self.root / "raw"
        raw.write_bytes(b"fixture" * 10000)
        attempt = self.root / "attempt"
        attempt.mkdir()
        # Substitute a failing encoder in an isolated copy of the real boundary.
        wrapper = self.root / "pib-stream-zstd"
        wrapper.write_text((RECIPE / "pib-stream-zstd").read_text().replace(
            "/usr/bin/zstd", "/bin/false"))
        shutil.copyfile(HELPER, self.root / HELPER.name)
        process = subprocess.run(["bash", str(wrapper), str(raw), str(raw.stat().st_size), str(attempt)],
                                 capture_output=True)
        self.assertNotEqual(process.returncode, 0)

    def test_zstd_seed_and_variant(self):
        for name, data in (("seed", bytes(range(256)) * 10000), ("variant", b"variant\0" * 170003)):
            with self.subTest(name=name):
                raw = self.root / (name + ".raw")
                raw.write_bytes(data)
                attempt = self.root / name
                attempt.mkdir()
                command = ["bash", str(RECIPE / "pib-stream-zstd"), str(raw), str(len(data)), str(attempt)]
                process = subprocess.run(command, capture_output=True)
                self.assertEqual(process.returncode, 0, process.stderr)
                archive = (attempt / "image.zst").read_bytes()
                decoded = subprocess.run(["zstd", "-dc", str(attempt / "image.zst")],
                                         capture_output=True, check=True).stdout
                self.assertEqual(decoded, data)
                self.assertEqual(json.loads((attempt / "raw.json").read_text()),
                                 {"size_bytes": len(data), "sha256": sha(data)})
                self.assertEqual(json.loads((attempt / "zstd.json").read_text()),
                                 {"size_bytes": len(archive), "sha256": sha(archive)})
                frame = subprocess.run(["zstd", "-lv", str(attempt / "image.zst")],
                                       capture_output=True, text=True, check=True)
                self.assertIn("Decompressed Size", frame.stdout + frame.stderr)
                self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)
        bad = self.root / "bad"
        bad.mkdir()
        process = subprocess.run(["bash", str(RECIPE / "pib-stream-zstd"), str(raw),
                                  str(len(data) - 1), str(bad)], capture_output=True)
        self.assertNotEqual(process.returncode, 0)
        self.assertFalse((bad / "raw.json").exists())


@unittest.skipUnless(AVAILABLE, "requires Linux, Bash, xz, zstd and core utilities")
class AcquisitionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.uid, self.gid = os.geteuid(), os.getegid()
        if self.uid == 0:
            import pwd
            account = pwd.getpwnam("nobody")
            self.uid, self.gid = account.pw_uid, account.pw_gid
            os.chown(self.root, self.uid, self.gid)
        self.stage = self.root / "stage"
        self.recipe = self.stage / "recipe"
        self.runs = self.stage / "runs"
        for directory in (self.recipe, self.runs, self.root / "bin"):
            directory.mkdir(parents=True)
        if os.geteuid() == 0:
            os.chown(self.stage, self.uid, self.gid)
            os.chown(self.runs, self.uid, self.gid)
        for name in ("pib_hash_image_stream.py", "pib_download_cache.py", "pib-stream-hash-policy"):
            shutil.copyfile(RECIPE / name, self.recipe / name)
        script = (RECIPE / "pib-acquire-base-os").read_text()
        self.assertEqual(script.count("readonly staging_root='/home/pib/pib-image-stage'"), 1)
        self.script = self.root / "acquire"
        self.script.write_text(script.replace("readonly staging_root='/home/pib/pib-image-stage'",
                                               "readonly staging_root='" + str(self.stage) + "'"))
        for name, body in {
            "findmnt": "#!/bin/bash\nprintf '/dev/nvme0n1p2\\n'\n",
            "curl": '#!/bin/bash\nfor arg do :; done\ncp -- "$FIXTURE_CATALOG" "$arg"\n',
        }.items():
            path = self.root / "bin" / name
            path.write_text(body)
            path.chmod(0o755)
        # Intercept the network transport while keeping the real cache logic.
        (self.root / "sitecustomize.py").write_text(
            "import io, os, urllib.request\n"
            "class Response(io.BytesIO):\n"
            "    def geturl(self): return 'https://example.test/image.xz'\n"
            "def open_fixture(request, **kwargs):\n"
            "    data = open(os.environ['FIXTURE_ARCHIVE'], 'rb').read()\n"
            "    value = request.get_header('Range')\n"
            "    offset = int(value[6:-1]) if value else 0\n"
            "    result = Response(data[offset:])\n"
            "    result.status = 206 if offset else 200\n"
            "    result.headers = {'Content-Range': f'bytes {offset}-{len(data)-1}/{len(data)}'} if offset else {}\n"
            "    return result\n"
            "urllib.request.urlopen = open_fixture\n")
        self.raw = bytes(range(256)) * 10001
        self.archive = self.root / "archive.xz"
        self.archive.write_bytes(lzma.compress(self.raw))
        self.catalog = self.root / "catalog.json"
        self.env = dict(os.environ, PATH=str(self.root / "bin") + ":" + os.environ["PATH"],
                        PYTHONPATH=str(self.root), FIXTURE_ARCHIVE=str(self.archive),
                        FIXTURE_CATALOG=str(self.catalog), PIB_IMAGE_CACHE_ROOT=str(self.root / "cache"))

    def catalog_for(self, official_digest=True, size=None, digest=None):
        item = {"name": "Raspberry Pi OS (64-bit)", "description": "Desktop",
                "architecture": "armv8", "devices": ["pi4-64bit", "pi5-64bit"],
                "release_date": "2026-01-01", "url": "https://example.test/image.xz",
                "extract_sha256": digest or sha(self.raw),
                "extract_size": len(self.raw) if size is None else size,
                "image_download_size": self.archive.stat().st_size}
        if official_digest:
            item["image_download_sha256"] = sha(self.archive.read_bytes())
        self.catalog.write_text(json.dumps({"os_list": [item]}))

    def run_acquire(self, name, streaming=True, decoded=False):
        policy = self.recipe / "pib-stream-hash-policy"
        # This file is root-owned in the fixture, so replace it through the writable root.
        policy.unlink()
        policy.write_text(f"stream_zstd_hash=0\nstream_xz_hash={int(streaming)}\ndecoded_base_cache={int(decoded)}\n")
        run = self.runs / name
        run.mkdir()
        (run / "inputs").mkdir()
        assets = b"{}\n"
        (run / "asset-manifest.json").write_bytes(assets)
        lock = json.dumps({"schema_version": 1, "state": "assets-prepared", "run_id": name,
                           "assets": {"manifest_path": "asset-manifest.json",
                                      "manifest_sha256": sha(assets)}}).encode()
        lock_path = run / "build-lock.json"
        lock_path.write_bytes(lock)
        sidecar = run / "build-lock.json.sha256"
        sidecar.write_text(sha(lock) + "  build-lock.json\n")
        if os.geteuid() == 0:
            for path in (run, run / "inputs", lock_path, sidecar):
                os.chown(path, self.uid, self.gid)

        def drop_privileges():
            if os.geteuid() == 0:
                os.setgroups([])
                os.setgid(self.gid)
                os.setuid(self.uid)

        process = subprocess.run(["bash", str(self.script), str(lock_path)], env=self.env,
                                 capture_output=True, text=True, preexec_fn=drop_privileges)
        return process, run

    def test_baseline_stream_and_cache_hit(self):
        for official in (True, False):
            with self.subTest(official=official):
                self.catalog_for(official)
                for streaming in (False, True):
                    process, run = self.run_acquire(f"run-{official}-{streaming}", streaming)
                    self.assertEqual(process.returncode, 0, process.stdout + process.stderr)
                    image = (run / "inputs/base-os.img").read_bytes()
                    self.assertEqual(image, self.raw)
                    lock = json.loads((run / "build-lock.json").read_text())
                    self.assertEqual(lock["state"], "base-os-prepared")
                    self.assertEqual(lock["base_os"]["image_sha256"], sha(image))
                    self.assertEqual(lock["base_os"]["image_size_bytes"], len(image))
                    self.assertFalse(list((run / "inputs").glob(".base-os-stream.*")))

    def test_decoded_cache_acquisition(self):
        for official in (True, False):
            with self.subTest(official=official):
                self.catalog_for(official)
                for index in range(2):
                    process, run = self.run_acquire(f"decoded-{official}-{index}", decoded=True)
                    self.assertEqual(process.returncode, 0, process.stdout + process.stderr)
                    self.assertEqual((run / "inputs/base-os.img").read_bytes(), self.raw)
                    self.assertIn("BASE_OS_DECODED_" + ("MISS" if index == 0 and official else "HIT"),
                                  process.stdout)

    def test_invalid_images_do_not_advance(self):
        original = self.archive.read_bytes()
        for case in ("short", "oversized", "wrong_hash", "truncated"):
            with self.subTest(case=case):
                self.archive.write_bytes(original[:-12] if case == "truncated" else original)
                size = len(self.raw) + (1 if case == "short" else -1 if case == "oversized" else 0)
                self.catalog_for(size=size, digest="0" * 64 if case == "wrong_hash" else None)
                process, run = self.run_acquire("bad-" + case)
                self.assertNotEqual(process.returncode, 0, process.stdout)
                self.assertEqual(json.loads((run / "build-lock.json").read_text())["state"], "assets-prepared")
                self.assertFalse((run / "base-os.json").exists())
                self.assertFalse((run / "inputs/base-os.img").exists())
                self.assertFalse(list((run / "inputs").glob(".base-os-stream.*")))

    def test_compressed_digest_and_destination_collision(self):
        self.catalog_for()
        catalog = json.loads(self.catalog.read_text())
        catalog["os_list"][0]["image_download_sha256"] = "0" * 64
        self.catalog.write_text(json.dumps(catalog))
        process, run = self.run_acquire("wrong-download")
        self.assertNotEqual(process.returncode, 0)
        self.assertEqual(json.loads((run / "build-lock.json").read_text())["state"], "assets-prepared")
        self.assertFalse((run / "base-os.json").exists())
        self.catalog_for()
        # Simulate another writer creating the final destination before promotion.
        link = self.root / "bin/ln"
        link.write_text('#!/bin/bash\nfor arg do :; done\nprintf previous >"$arg"\nexec /bin/ln "$@"\n')
        link.chmod(0o755)
        process, run = self.run_acquire("collision")
        self.assertNotEqual(process.returncode, 0)
        self.assertEqual((run / "inputs/base-os.img").read_bytes(), b"previous")
        self.assertEqual(json.loads((run / "build-lock.json").read_text())["state"], "assets-prepared")
        self.assertFalse((run / "base-os.json").exists())
        self.assertFalse(list((run / "inputs").glob(".base-os-stream.*")))

    def test_historical_source_and_corrupt_hit_recovery(self):
        self.catalog_for(False)
        first, _ = self.run_acquire("cold")
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        catalog = json.loads(self.catalog.read_text())
        catalog["os_list"][0]["url"] = "https://example.test/new-selection.xz"
        self.catalog.write_text(json.dumps(catalog))
        warm, run = self.run_acquire("warm")
        self.assertEqual(warm.returncode, 0, warm.stdout + warm.stderr)
        manifest = json.loads((run / "base-os.json").read_text())
        self.assertEqual(manifest["url"], "https://example.test/new-selection.xz")
        self.assertEqual(manifest["download_source"], "https://example.test/image.xz")
        self.assertEqual(manifest["download_sha256_status"], "historical")
        self.assertEqual(manifest["download_sha256_verified"], sha(self.archive.read_bytes()))
        obj = self.root / "cache/objects/sha256" / sha(self.archive.read_bytes())
        corrupt = bytearray(obj.read_bytes())
        corrupt[len(corrupt) // 2] ^= 1
        obj.write_bytes(corrupt)
        recovered, run = self.run_acquire("recovered")
        self.assertEqual(recovered.returncode, 0, recovered.stdout + recovered.stderr)
        self.assertIn("BASE_OS_CACHE_RETRY", recovered.stdout)
        self.assertEqual((run / "inputs/base-os.img").read_bytes(), self.raw)
        manifest = json.loads((run / "base-os.json").read_text())
        self.assertEqual(manifest["download_sha256_status"], "observed")
        self.assertEqual(manifest["download_source"], "https://example.test/new-selection.xz")

    def test_unknown_archive_size(self):
        self.catalog_for(False)
        catalog = json.loads(self.catalog.read_text())
        del catalog["os_list"][0]["image_download_size"]
        self.catalog.write_text(json.dumps(catalog))
        process, run = self.run_acquire("unknown-size")
        self.assertEqual(process.returncode, 0, process.stdout + process.stderr)
        self.assertEqual((run / "inputs/base-os.img").read_bytes(), self.raw)

    def test_bad_redownload_does_not_advance(self):
        self.catalog_for(False)
        first, _ = self.run_acquire("cold")
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        obj = self.root / "cache/objects/sha256" / sha(self.archive.read_bytes())
        broken = bytearray(obj.read_bytes())
        broken[len(broken) // 2] ^= 1
        obj.write_bytes(broken)
        # The current source also serves a bad archive on the retry.
        self.archive.write_bytes(broken)
        failed, run = self.run_acquire("bad-retry")
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn("BASE_OS_CACHE_RETRY", failed.stdout)
        self.assertEqual(json.loads((run / "build-lock.json").read_text())["state"], "assets-prepared")
        self.assertFalse((run / "base-os.json").exists())
        self.assertFalse((run / "inputs/base-os.img").exists())
        self.assertFalse((run / "inputs/base-os.img.xz").exists())

    def test_partial_is_bound_to_source(self):
        self.catalog_for(False)
        identity = sha(self.raw)
        old_source = sha(json.dumps(["https://example.test/other.xz", len(self.raw),
                                     self.archive.stat().st_size]).encode())
        partial = self.root / "cache/partial" / ("image-" + identity + "-" + old_source + "-resume")
        partial.mkdir(parents=True)
        (partial / "image.xz").write_bytes(b"unrelated partial")
        if os.geteuid() == 0:
            for path in (self.root / "cache", self.root / "cache/partial", partial, partial / "image.xz"):
                os.chown(path, self.uid, self.gid)
        process, run = self.run_acquire("different-source")
        self.assertEqual(process.returncode, 0, process.stdout + process.stderr)
        self.assertEqual((run / "inputs/base-os.img").read_bytes(), self.raw)
        self.assertEqual((partial / "image.xz").read_bytes(), b"unrelated partial")

    def test_resumed_unidentified_archive(self):
        self.catalog_for(False)
        identity = sha(self.raw)
        source_key = sha(json.dumps(["https://example.test/image.xz", len(self.raw),
                                     self.archive.stat().st_size]).encode())
        partial = self.root / "cache/partial" / ("image-" + identity + "-" + source_key + "-resume")
        partial.mkdir(parents=True)
        (partial / "image.xz").write_bytes(self.archive.read_bytes()[:19])
        if os.geteuid() == 0:
            for path in (self.root / "cache", self.root / "cache/partial", partial, partial / "image.xz"):
                os.chown(path, self.uid, self.gid)
        process, run = self.run_acquire("resume")
        self.assertEqual(process.returncode, 0, process.stdout + process.stderr)
        self.assertEqual((run / "inputs/base-os.img").read_bytes(), self.raw)
        self.assertFalse(partial.exists())


if __name__ == "__main__":
    unittest.main()
