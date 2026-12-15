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
            self.assertEqual(index_json["manifests"][0]["annotations"]["org.opencontainers.image.ref.name"],
                             "ghcr.io/test/image:v1")
            for data in (config, layer, manifest):
                member = "blobs/sha256/" + ghcr.digest_bytes(data).split(":")[1]
                self.assertEqual(archive.extractfile(member).read(), data)


if __name__ == "__main__":
    unittest.main()
