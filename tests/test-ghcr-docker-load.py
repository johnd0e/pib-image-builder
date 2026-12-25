"""Exercise the GHCR recovery archive against the CI Docker daemon."""
import gzip
import importlib.machinery
import importlib.util
import io
import json
import os
import socket
import subprocess
import sys
import tarfile
import tempfile
import uuid
from pathlib import Path
from unittest.mock import patch

loader = importlib.machinery.SourceFileLoader("ghcr", "recipe/pib-fetch-ghcr-image.py")
spec = importlib.util.spec_from_loader(loader.name, loader)
ghcr = importlib.util.module_from_spec(spec)
loader.exec_module(ghcr)

layer_buffer = io.BytesIO()
with tarfile.open(fileobj=layer_buffer, mode="w") as archive:
    data = b"fixture"
    entry = tarfile.TarInfo("fixture.txt")
    entry.size = len(data)
    archive.addfile(entry, io.BytesIO(data))
raw_layer = layer_buffer.getvalue()
layer = gzip.compress(raw_layer, compresslevel=0, mtime=0)
config = json.dumps({
    "architecture": "arm64", "os": "linux",
    "rootfs": {"type": "layers", "diff_ids": [ghcr.digest_bytes(raw_layer)]},
    "config": {},
}).encode()

def descriptor(data, media_type):
    return {"digest": ghcr.digest_bytes(data), "size": len(data), "mediaType": media_type}

manifest = json.dumps({
    "schemaVersion": 2, "mediaType": "application/vnd.oci.image.manifest.v1+json",
    "config": descriptor(config, "application/vnd.oci.image.config.v1+json"),
    "layers": [descriptor(layer, "application/vnd.oci.image.layer.v1.tar+gzip")],
}).encode()
index = json.dumps({
    "schemaVersion": 2, "manifests": [
        dict(descriptor(manifest, "application/vnd.oci.image.manifest.v1+json"),
             platform={"os": "linux", "architecture": "arm64"})
    ],
}).encode()

class Response(io.BytesIO):
    status = 200
    headers = {}

def request(url, headers=None):
    if "/token?" in url:
        return Response(b'{"token":"fixture"}')
    if url.endswith("/manifests/" + reference.rsplit(":", 1)[1]):
        return Response(index)
    if url.endswith("/manifests/" + ghcr.digest_bytes(manifest)):
        return Response(manifest)
    for data in (config, layer):
        if url.endswith("/blobs/" + ghcr.digest_bytes(data)):
            return Response(data)
    raise AssertionError(url)

reference = "ghcr.io/pib-test/oci-recovery:" + uuid.uuid4().hex
original_dns = socket.getaddrinfo
try:
    with tempfile.TemporaryDirectory() as temporary, \
         patch.object(ghcr, "open_url", side_effect=request), \
         patch.object(sys, "argv", ["helper", reference, temporary]):
        ghcr.main()
    image = json.loads(subprocess.check_output(["docker", "image", "inspect", reference]))[0]
    assert image["Os"] == "linux" and image["Architecture"] == "arm64"
    # Docker's inspect Id may identify the OCI manifest with the containerd store.
    # The build contract pins the config digest from docker save instead.
    saved = subprocess.check_output(["docker", "save", reference])
    with tarfile.open(fileobj=io.BytesIO(saved)) as archive:
        saved_manifest = json.load(archive.extractfile("manifest.json"))
        entry = next(item for item in saved_manifest if reference in item["RepoTags"])
        saved_config = archive.extractfile(entry["Config"]).read()
        assert ghcr.digest_bytes(saved_config) == ghcr.digest_bytes(config)
    # Docker can load a foreign manifest without unpacking its layers. Keep
    # the clean ARM64 import above and exercise corruption with native layers
    # so the daemon actually executes the unpack and diagnostic path.
    native_architecture = subprocess.check_output(
        ["docker", "version", "--format", "{{.Server.Arch}}"], text=True
    ).strip()
    assert native_architecture
    with patch.object(ghcr, "TARGET_ARCHITECTURE", native_architecture):
        # Feed corrupt bytes past the downloader to exercise Docker's own error
        # reporting. The selected tag must survive both rejected attempts.
        selected_id = image["Id"]
        for case in ("bit-flip", "wrong-layer"):
            # Each expected layer must be absent from Docker's content store.
            # Reusing the control layer lets Docker satisfy the descriptor locally.
            payload = (case + "-" + uuid.uuid4().hex).encode()
            def make_layer(content):
                buffer = io.BytesIO()
                with tarfile.open(fileobj=buffer, mode="w") as archive:
                    entry = tarfile.TarInfo("unique-fixture.txt")
                    entry.size = len(content)
                    archive.addfile(entry, io.BytesIO(content))
                return buffer.getvalue()

            expected_raw = make_layer(payload)
            layer = gzip.compress(expected_raw, compresslevel=0, mtime=0)
            config = json.dumps({
                "architecture": native_architecture, "os": "linux",
                "rootfs": {"type": "layers", "diff_ids": [ghcr.digest_bytes(expected_raw)]},
                "config": {},
            }).encode()
            manifest = json.dumps({
                "schemaVersion": 2, "mediaType": "application/vnd.oci.image.manifest.v1+json",
                "config": descriptor(config, "application/vnd.oci.image.config.v1+json"),
                "layers": [descriptor(layer, "application/vnd.oci.image.layer.v1.tar+gzip")],
            }).encode()
            index = json.dumps({"schemaVersion": 2, "manifests": [
                dict(descriptor(manifest, "application/vnd.oci.image.manifest.v1+json"),
                     platform={"os": "linux", "architecture": native_architecture})
            ]}).encode()
            if case == "bit-flip":
                flipped = bytearray(layer)
                flipped[len(flipped) // 2] ^= 1
                invalid = bytes(flipped)
            else:
                wrong_raw = make_layer(b"X" + payload[1:])
                invalid = gzip.compress(wrong_raw, compresslevel=0, mtime=0)
                assert len(invalid) == len(layer) and invalid != layer
            with tempfile.TemporaryDirectory() as temporary:
                directory = Path(temporary)
                config_path, layer_path = directory / "config", directory / "layer"
                config_path.write_bytes(config)
                layer_path.write_bytes(invalid)

                def corrupt_blob(_base, item, _headers, *_args):
                    return config_path if item["digest"] == ghcr.digest_bytes(config) else layer_path

                with patch.dict(os.environ, {"PIB_IMAGE_CACHE_ROOT": ""}), \
                     patch.object(ghcr, "open_url", side_effect=request), \
                     patch.object(ghcr, "fetch_blob", side_effect=corrupt_blob), \
                     patch.object(sys, "argv", ["helper", reference, str(directory / "run")]):
                    try:
                        ghcr.main()
                    except (RuntimeError, BrokenPipeError):
                        pass
                    else:
                        raise AssertionError(f"{case} was accepted")
                after = json.loads(subprocess.check_output(["docker", "image", "inspect", reference]))[0]
                assert after["Id"] == selected_id, f"{case} changed the selected tag"
        # Verify a same-size corrupt shared hit is rejected, invalidated, and
        # recovered by a verified download on the next attempt.
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            shared = ghcr.Cache(directory / "shared")
            for data in (config, layer):
                source = directory / ghcr.digest_bytes(data).split(":")[1]
                source.write_bytes(data)
                shared.put(source.name, source, len(data), "fixture")
            layer_key = ghcr.digest_bytes(layer).split(":")[1]
            (shared.objects / layer_key).write_bytes(invalid)
            with patch.dict(os.environ, {"PIB_IMAGE_CACHE_ROOT": str(shared.root)}), \
                 patch.object(ghcr, "open_url", side_effect=request), \
                 patch.object(ghcr, "file_digest", side_effect=AssertionError("warm hit rehashed")), \
                 patch.object(sys, "argv", ["helper", reference, str(directory / "run")]):
                try:
                    ghcr.main()
                except (RuntimeError, BrokenPipeError):
                    pass
                else:
                    raise AssertionError("corrupt shared hit was accepted")
            assert not (shared.objects / layer_key).exists()
            after = json.loads(subprocess.check_output(["docker", "image", "inspect", reference]))[0]
            assert after["Id"] == selected_id
            with patch.dict(os.environ, {"PIB_IMAGE_CACHE_ROOT": str(shared.root)}), \
                 patch.object(ghcr, "open_url", side_effect=request), \
                 patch.object(sys, "argv", ["helper", reference, str(directory / "run")]):
                ghcr.main()
            assert (shared.objects / layer_key).read_bytes() == layer
    print("GHCR_DOCKER_LOAD=PASS")
finally:
    socket.getaddrinfo = original_dns
    subprocess.run(["docker", "image", "rm", reference], check=False)
