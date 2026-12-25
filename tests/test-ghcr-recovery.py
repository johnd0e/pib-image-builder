import importlib.machinery
import importlib.util
import io
import json
import socket
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

loader = importlib.machinery.SourceFileLoader("ghcr", sys.argv.pop(1))
spec = importlib.util.spec_from_loader(loader.name, loader)
ghcr = importlib.util.module_from_spec(spec)
loader.exec_module(ghcr)


class Response(io.BytesIO):
    def __init__(self, data, status=200, headers=None):
        super().__init__(data)
        self.status = status
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class KeepOpen(io.BytesIO):
    def close(self):
        pass


class FakeDocker:
    def __init__(self):
        self.stdin = KeepOpen()
        self.killed = False

    def wait(self):
        return 0

    def kill(self):
        self.killed = True


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(ghcr, "finish_staged_image")
        self.finish = patcher.start()
        self.addCleanup(patcher.stop)

    def test_docker_output_gate(self):
        for diagnostic in (b"Error unpacking image", b"content digest sha256:abc not found",
                           b"failed to extract layer", b"unexpected commit digest"):
            with self.subTest(diagnostic=diagnostic):
                output = io.BytesIO(b"x" * 65530 + diagnostic + b"\nLoaded image: example\n")
                with patch.object(ghcr.sys, "stderr", io.StringIO()):
                    self.assertTrue(ghcr.inspect_docker_load_output(output))
        with patch.object(ghcr.sys, "stderr", io.StringIO()):
            self.assertFalse(ghcr.inspect_docker_load_output(io.BytesIO(b"Loaded image: example\n")))

    def test_rejected_load_never_promotes(self):
        config = json.dumps({"os": "linux", "architecture": "arm64"}).encode()
        descriptor = {"digest": ghcr.digest_bytes(config), "size": len(config)}
        manifest = json.dumps({"schemaVersion": 2, "mediaType": "application/vnd.oci.image.manifest.v1+json",
                               "config": descriptor, "layers": []}).encode()

        def request(url, headers=None):
            if "/token?" in url:
                return Response(b'{"token":"fixture"}')
            if url.endswith("/manifests/v1"):
                return Response(manifest)
            if url.endswith("/blobs/" + descriptor["digest"]):
                return Response(config)
            raise AssertionError(url)

        def docker(*args, **kwargs):
            kwargs["stdout"].write(b"Error unpacking image: content digest sha256:abc not found\nLoaded image: example\n")
            return FakeDocker()

        with tempfile.TemporaryDirectory() as temporary, \
             patch.object(ghcr, "open_url", side_effect=request), \
             patch.object(ghcr.subprocess, "Popen", side_effect=docker), \
             patch.object(ghcr, "finish_staged_image") as finish, \
             patch.object(ghcr.sys, "stderr", io.StringIO()), \
             patch.object(sys, "argv", ["helper", "ghcr.io/test/image:v1", temporary]):
            with self.assertRaisesRegex(RuntimeError, "docker load rejected"):
                ghcr.main()
            finish.assert_called_once()
            staging, selected, promote = finish.call_args.args
            self.assertTrue(staging.startswith("ghcr.io/test/image:pib-image-stage-"))
            self.assertEqual(selected, "ghcr.io/test/image:v1")
            self.assertFalse(promote)

    @unittest.skipUnless(__import__("os").name == "posix", "shared cache requires flock")
    def test_invalidation_preserves_concurrent_replacement(self):
        import os
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            shared = ghcr.Cache(root / "cache")
            data = b"verified blob"
            key = ghcr.digest_bytes(data).split(":")[1]
            source = root / "source"
            source.write_bytes(data)
            shared.put(key, source)
            stamp = ghcr.shared_hit_stamp(shared, key, len(data))
            self.assertIsNotNone(stamp)
            replacement = root / "replacement"
            replacement.write_bytes(data)
            with shared.lock(key):
                os.replace(replacement, shared.objects / key)
            ghcr.invalidate_cached_hits([(shared, key, stamp)], set())
            self.assertEqual((shared.objects / key).read_bytes(), data)

    def test_bad_download_never_becomes_a_verified_object(self):
        data = b"expected layer"
        descriptor = {"digest": ghcr.digest_bytes(data), "size": len(data)}
        with tempfile.TemporaryDirectory() as temporary, \
             patch.object(ghcr, "open_url", side_effect=lambda *a, **k: Response(b"X" * len(data))) as request, \
             patch.object(ghcr.time, "sleep"):
            cache = Path(temporary)
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                ghcr.fetch_blob("https://ghcr.io/v2/test", descriptor, lambda: {}, cache)
            self.assertEqual(request.call_count, 6)
            self.assertFalse((cache / descriptor["digest"].split(":")[1]).exists())

    @unittest.skipUnless(__import__("os").name == "posix", "shared cache requires flock")
    def test_missing_metadata_requires_hash(self):
        data = b"verified blob"
        key = ghcr.digest_bytes(data).split(":")[1]
        with tempfile.TemporaryDirectory() as temporary:
            shared = ghcr.Cache(Path(temporary) / "cache")
            (shared.objects / key).write_bytes(data)
            self.assertIsNone(ghcr.shared_hit_stamp(shared, key, len(data)))
            with patch.object(ghcr, "file_digest", wraps=ghcr.file_digest) as digest:
                result = ghcr.fetch_blob("https://ghcr.io/v2/test",
                                         {"digest": "sha256:" + key, "size": len(data)},
                                         lambda: {}, shared.objects)
            self.assertEqual(result.read_bytes(), data)
            digest.assert_called_once()

    def test_partial_download_resumes_and_checks_digest(self):
        data = b"layer bytes" * 100
        digest = ghcr.digest_bytes(data)
        descriptor = {"digest": digest, "size": len(data)}
        with tempfile.TemporaryDirectory() as temporary:
            cache = Path(temporary)
            partial = (cache / digest.split(":")[1]).with_suffix(".partial")
            partial.write_bytes(data[:17])
            def request(url, headers):
                self.assertEqual(headers["Range"], "bytes=17-")
                return Response(data[17:], 206, {"Content-Range": f"bytes 17-{len(data)-1}/{len(data)}"})
            with patch.object(ghcr, "open_url", side_effect=request):
                path = ghcr.fetch_blob("https://ghcr.io/v2/test", descriptor, lambda: {}, cache)
            self.assertEqual(path.read_bytes(), data)
            self.assertFalse(partial.exists())

    @unittest.skipUnless(__import__("os").name == "posix", "shared cache requires flock")
    def test_shared_blobs_survive_import(self):
        import os
        config = json.dumps({"os": "linux", "architecture": "arm64"}).encode()
        layer = b"shared-layer"
        descriptor = lambda data: {"digest": ghcr.digest_bytes(data), "size": len(data)}
        manifest = json.dumps({"schemaVersion": 2, "mediaType": "application/vnd.oci.image.manifest.v1+json",
                               "config": descriptor(config), "layers": [descriptor(layer)]}).encode()
        index = json.dumps({"schemaVersion": 2, "manifests": [
            dict(descriptor(manifest), platform={"os": "linux", "architecture": "arm64"})
        ]}).encode()
        downloads = []

        def request(url, headers=None):
            if "/token?" in url:
                return Response(b'{"token":"fixture"}')
            if url.endswith("/manifests/v1"):
                return Response(index)
            if url.endswith("/manifests/" + ghcr.digest_bytes(manifest)):
                return Response(manifest)
            for data in (config, layer):
                if url.endswith("/blobs/" + ghcr.digest_bytes(data)):
                    downloads.append(data)
                    return Response(data)
            raise AssertionError(url)

        original_dns = socket.getaddrinfo
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            try:
                with patch.dict(os.environ, {"PIB_IMAGE_CACHE_ROOT": str(root / "shared")}), \
                     patch.object(ghcr, "open_url", side_effect=request), \
                     patch.object(ghcr.subprocess, "Popen", side_effect=lambda *a, **k: FakeDocker()), \
                     patch.object(sys, "argv", ["helper", "ghcr.io/test/image:v1", str(root / "run")]):
                    ghcr.main()
                    with patch.object(ghcr, "file_digest", side_effect=AssertionError("warm cache rehashed")):
                        ghcr.main()
                    key = ghcr.digest_bytes(layer).split(":")[1]
                    obj = root / "shared/objects/sha256" / key
                    obj.write_bytes(b"X" * len(layer))

                    def rejected_docker(*args, **kwargs):
                        kwargs["stdout"].write(
                            ("Error unpacking image: content digest sha256:" + key + " not found\n").encode())
                        return FakeDocker()

                    with patch.object(ghcr.subprocess, "Popen", side_effect=rejected_docker):
                        with self.assertRaisesRegex(RuntimeError, "docker load rejected"):
                            ghcr.main()
                    self.assertFalse(obj.exists())
                    self.assertTrue((root / "shared/objects/sha256" / ghcr.digest_bytes(config).split(":")[1]).exists())
                    ghcr.main()
                self.assertEqual(downloads, [config, layer, layer])
                for data in (config, layer):
                    key = ghcr.digest_bytes(data).split(":")[1]
                    self.assertEqual((root / "shared/objects/sha256" / key).read_bytes(), data)
            finally:
                socket.getaddrinfo = original_dns

    def test_metadata_retries_transient_http_errors(self):
        error = ghcr.urllib.error.HTTPError("https://ghcr.io", 503, "unavailable", {}, None)
        with patch.object(ghcr, "open_url", side_effect=[error, Response(b"ok")]) as request, \
             patch.object(ghcr.time, "sleep") as sleep:
            self.assertEqual(ghcr.read_metadata("https://ghcr.io"), b"ok")
            self.assertEqual(request.call_count, 2)
            sleep.assert_called_once_with(2)

    def test_metadata_does_not_retry_not_found(self):
        error = ghcr.urllib.error.HTTPError("https://ghcr.io", 404, "not found", {}, None)
        with patch.object(ghcr, "open_url", side_effect=error) as request, \
             patch.object(ghcr.time, "sleep") as sleep:
            with self.assertRaises(ghcr.urllib.error.HTTPError):
                ghcr.read_metadata("https://ghcr.io")
            self.assertEqual(request.call_count, 1)
            sleep.assert_not_called()

    def test_oci_stream_contains_verified_arm64_image(self):
        config = json.dumps({"os": "linux", "architecture": "arm64"}).encode()
        layer = b"compressed-layer"
        descriptor = lambda data: {"digest": ghcr.digest_bytes(data), "size": len(data)}
        manifest = json.dumps({"schemaVersion": 2, "mediaType": "application/vnd.oci.image.manifest.v1+json",
                               "config": descriptor(config), "layers": [descriptor(layer)]}).encode()
        index = json.dumps({"schemaVersion": 2, "manifests": [
            dict(descriptor(manifest), platform={"os": "linux", "architecture": "arm64"})
        ]}).encode()
        def request(url, headers=None):
            if "/token?" in url:
                return Response(b'{"token":"fixture"}')
            if url.endswith("/manifests/v1"):
                return Response(index)
            if url.endswith("/manifests/" + ghcr.digest_bytes(manifest)):
                return Response(manifest)
            for data in (config, layer):
                if url.endswith("/blobs/" + ghcr.digest_bytes(data)):
                    return Response(data)
            raise AssertionError(url)
        docker = FakeDocker()
        original_dns = socket.getaddrinfo
        with tempfile.TemporaryDirectory() as temporary, \
             patch.object(ghcr, "open_url", side_effect=request), \
             patch.object(ghcr.subprocess, "Popen", return_value=docker), \
             patch.object(sys, "argv", ["helper", "ghcr.io/test/image:v1", temporary]):
            try:
                ghcr.main()
            finally:
                socket.getaddrinfo = original_dns
        docker.stdin.seek(0)
        with tarfile.open(fileobj=docker.stdin) as archive:
            index_json = json.load(archive.extractfile("index.json"))
            self.assertTrue(index_json["manifests"][0]["annotations"]["org.opencontainers.image.ref.name"].startswith(
                "ghcr.io/test/image:pib-image-stage-"))
            for data in (config, layer, manifest):
                member = "blobs/sha256/" + ghcr.digest_bytes(data).split(":")[1]
                self.assertEqual(archive.extractfile(member).read(), data)


if __name__ == "__main__":
    unittest.main()
