#!/usr/bin/env bash
set -Eeuo pipefail

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
workflow="$repo_root/.github/workflows/pib-image-builder.yml"
grep -Fq 'python3 "$PIB_IMAGE_RECIPE_DIR/pib-image-http-server" publish "$PIB_RUN_ID" "$PIB_VARIANT"' "$workflow" \
  || { echo 'Workflow must invoke the Imager publisher with Python.' >&2; exit 1; }
grep -Fq 'Create the Raspberry Pi Imager manifest' "$workflow" \
  || { echo 'Workflow must publish the Imager-compatible release manifest.' >&2; exit 1; }
grep -Fq 'PIB_RUN_ID: ${{ needs.prepare.outputs.run_id }}' "$workflow" \
  || { echo 'Publication must use the prepared run identity.' >&2; exit 1; }
grep -Fq 'init_format": "cloudinit-rpi"' "$repo_root/recipe/pib-image-http-server" \
  || { echo 'LAN catalog must advertise Raspberry Pi Trixie cloud-init customisation.' >&2; exit 1; }
grep -Fq 'CLOUDINIT_RPI_PREFLIGHT=PASS seed=/boot/firmware' "$repo_root/recipe/pib-image-preflight" \
  || { echo 'Image preflight must verify the cloudinit-rpi prerequisites.' >&2; exit 1; }
grep -Fq 'After=local-fs.target cloud-final.service' "$repo_root/recipe/pib-first-boot.service" \
  || { echo 'PIB first boot must wait for Imager cloud-init customisation.' >&2; exit 1; }
if grep -Fq 'bash "$PIB_IMAGE_RECIPE_DIR/pib-image-http-server" publish' "$workflow"; then
  echo 'Workflow must not invoke the Python Imager publisher with Bash.' >&2
  exit 1
fi
temporary="$(mktemp -d)"
trap 'rm -rf -- "$temporary"' EXIT
run_id='20261211T150000Z-v0.7.20-12345'
variant='pib5edu'
run_dir="$temporary/runs/$run_id"
log_dir="$temporary/logs/$run_id"
candidate_dir="$temporary/candidates/$run_id"
output_dir="$temporary/output"
mkdir -p "$run_dir" "$log_dir" "$candidate_dir" "$output_dir"
image_name='pib-image test#.img.zst'
image="$candidate_dir/$image_name"
printf 'fixture-image-payload\n' >"$image"
image_sha="$(sha256sum "$image" | awk '{print $1}')"
raw_sha='aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'
cat >"$run_dir/build-lock.json" <<EOF
{"schema_version":1,"state":"prepared","run_id":"$run_id","software_version":"v0.7.20","variants":["$variant"],"sources":{"pib-backend":{"commit":"1111111111111111111111111111111111111111"},"cerebra":{"commit":"2222222222222222222222222222222222222222"}}}
EOF
printf 'result=PASS\nrun_id=%s\n' "$run_id" >"$log_dir/matrix.status"
cat >"$log_dir/build-$variant.status" <<EOF
result=PASS
run_id=$run_id
variant=$variant
preflight=PASS
image=$image
image_sha256=$image_sha
EOF
python3 - "$image" "$image_name" "$image_sha" "$raw_sha" <<'PY'
import json, sys
from pathlib import Path
image, name, compressed_sha, raw_sha = sys.argv[1:]
artifact = {
    "path": name,
    "sha256": compressed_sha,
    "size_bytes": Path(image).stat().st_size,
    "extract_sha256": raw_sha,
    "extract_size_bytes": 4096,
}
Path(image + ".manifest.json").write_text(json.dumps({
    "run_id": "20261211T150000Z-v0.7.20-12345",
    "variant": "pib5edu",
    "software_version": "v0.7.20",
    "preflight": "PASS",
    "completed_at": "2026-12-11T15:00:00Z",
    "artifact": artifact,
}), encoding="utf-8")
Path(image + ".sha256").write_text(compressed_sha + "  " + name + "\n", encoding="utf-8")
PY

PIB_IMAGE_RUNS_ROOT="$temporary/runs" \
PIB_IMAGE_LOGS_ROOT="$temporary/logs" \
PIB_IMAGE_CANDIDATE_ROOT="$temporary/candidates" \
PIB_IMAGE_IMAGER_BASE_URL='http://192.168.1.78:8765' \
RUNNER_TEMP="$output_dir" \
GITHUB_REPOSITORY='johnd0e/pib-image-builder' \
GITHUB_SERVER_URL='https://github.com' \
GITHUB_RUN_ID='987654321' \
GITHUB_OUTPUT="$output_dir/github-output" \
python3 "$repo_root/scripts/create-release-manifest.py" "$run_id" "$variant"

grep -Fxq 'software_version=v0.7.20' "$output_dir/github-output" \
  || { echo 'Manifest generator must expose the locked software version as a workflow output.' >&2; exit 1; }

manifest="$output_dir/pib5edu-v0.7.20.rpi-imager-manifest"
python3 - "$manifest" "$run_id" "$image_name" "$image_sha" "$raw_sha" <<'PY'
import json, sys
from pathlib import Path
manifest_path, run_id, filename, compressed_sha, raw_sha = sys.argv[1:]
manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
assert set(manifest) == {"imager", "os_list"}
assert manifest["imager"]["url"] == "https://www.raspberrypi.com/software/"
assert manifest["imager"]["devices"][0]["tags"] == ["pi5-64bit"]
image, = manifest["os_list"]
assert image["name"] == "PIB — Raspberry Pi 5 Edu — v0.7.20"
assert image["url"] == "http://192.168.1.78:8765/v/" + run_id + "/pib-image%20test%23.img.zst"
assert image["image_download_sha256"] == compressed_sha
assert image["extract_sha256"] == raw_sha
assert image["init_format"] == "cloudinit-rpi"
assert image["devices"] == ["pi5-64bit"]
assert image["description"] == "Configure network and SSH in Imager. Leave username and password blank."
assert image["pib_preflight"] == "PASS"
PY

PIB_IMAGE_RUNS_ROOT="$temporary/runs" \
PIB_IMAGE_LOGS_ROOT="$temporary/logs" \
PIB_IMAGE_CANDIDATE_ROOT="$temporary/candidates" \
PIB_IMAGE_IMAGER_BASE_URL='http://192.168.1.78:8765' \
RUNNER_TEMP="$output_dir" \
GITHUB_REPOSITORY='' GITHUB_RUN_ID='' GITHUB_OUTPUT='' \
python3 "$repo_root/scripts/create-release-manifest.py" "$run_id" "$variant"

python3 - "$manifest" <<'PY'
import json, sys
from pathlib import Path
image, = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))["os_list"]
assert image["description"] == "Configure network and SSH in Imager. Leave username and password blank."
assert image["pib_preflight"] == "PASS"
PY

python3 - "$temporary/manifest-without-links.rpi-imager-manifest" <<'PY'
import json, sys
from pathlib import Path
Path(sys.argv[1]).write_text(json.dumps({
    "imager": {"devices": []},
    "os_list": [{"name": "PIB — v0.7.20", "description": "no link", "init_format": "cloudinit-rpi"}],
}), encoding="utf-8")
PY
if GITHUB_REPOSITORY='johnd0e/pib-image-builder' GITHUB_TOKEN='test-token' \
  python3 "$repo_root/scripts/publish-release-manifest.py" v0.7.20 "$temporary/manifest-without-links.rpi-imager-manifest" >/dev/null 2>&1; then
  echo 'Release publisher accepted a manifest without verified image links.' >&2
  exit 1
fi

python3 - "$repo_root/scripts/publish-release-manifest.py" "$temporary/pib5edu-v0.7.20.rpi-imager-manifest" <<'PY'
import hashlib
import json
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

publisher, manifest_path = sys.argv[1:]
manifest = {
    "imager": {"devices": [{"tags": ["pi5-64bit"]}]},
    "os_list": [{
        "name": "PIB — Raspberry Pi 5 Edu — v0.7.20",
        "description": "Configure network and SSH in Imager. Leave username and password blank.",
        "pib_preflight": "PASS",
        "init_format": "cloudinit-rpi",
        "url": "http://192.168.1.78:8765/v/run/image.img.zst",
        "image_download_size": 100,
        "image_download_sha256": "a" * 64,
        "extract_size": 200,
        "extract_sha256": "b" * 64,
    }],
}
Path(manifest_path).write_text(json.dumps(manifest), encoding="utf-8")
requests = []
uploaded = []

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def send_json(self, status, value):
        content = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        requests.append(("GET", self.path))
        assert self.path == "/repos/johnd0e/pib-image-builder/releases/tags/v0.7.20"
        self.send_json(200, {
            "draft": False,
            "prerelease": False,
            "tag_name": "v0.7.20",
            "body": "Operator release notes must remain unchanged.",
            "assets": [
                {"id": 10, "name": "pib-images-v0.7.20-run-1-attempt-1.rpi-imager-manifest"},
                {"id": 11, "name": "pib-image-manifest-v0.7.20-run-2-attempt-1.json"},
                {"id": 12, "name": "user-notes.txt"},
                *uploaded,
            ],
            "upload_url": f"http://127.0.0.1:{self.server.server_port}/uploads/123/assets{{?name,label}}",
        })

    def do_POST(self):
        requests.append(("POST", self.path))
        query = parse_qs(urlsplit(self.path).query)
        payload = self.rfile.read(int(self.headers["Content-Length"]))
        assert query["name"] == ["pib5edu-v0.7.20.rpi-imager-manifest"]
        assert json.loads(payload) == manifest
        asset = {"name": query["name"][0], "state": "uploaded", "size": len(payload), "id": 20,
                 "digest": "sha256:" + hashlib.sha256(payload).hexdigest(),
                 "browser_download_url": "https://github.com/asset"}
        uploaded.append(asset)
        self.send_json(201, asset)

    def do_DELETE(self):
        requests.append(("DELETE", self.path))
        assert self.path in {
            "/repos/johnd0e/pib-image-builder/releases/assets/10",
            "/repos/johnd0e/pib-image-builder/releases/assets/11",
        }
        self.send_response(204)
        self.end_headers()

server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
thread = threading.Thread(target=server.serve_forever, daemon=True)
thread.start()
try:
    env = {
        **__import__("os").environ,
        "GITHUB_API_URL": f"http://127.0.0.1:{server.server_port}",
        "GITHUB_REPOSITORY": "johnd0e/pib-image-builder",
        "GITHUB_TOKEN": "fixture-token",
        "GITHUB_RUN_ID": "987654321",
        "GITHUB_RUN_ATTEMPT": "1",
    }
    result = subprocess.run([sys.executable, publisher, "v0.7.20", manifest_path], env=env, text=True, capture_output=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "PIB_RELEASE_MANIFEST_UPLOAD=PASS" in result.stdout
    assert requests == [
        ("GET", "/repos/johnd0e/pib-image-builder/releases/tags/v0.7.20"),
        ("POST", "/uploads/123/assets?name=pib5edu-v0.7.20.rpi-imager-manifest"),
        ("GET", "/repos/johnd0e/pib-image-builder/releases/tags/v0.7.20"),
    ], requests
finally:
    server.shutdown()
    server.server_close()
    thread.join()
PY

# Exercise the generated manifest through the publisher against an existing release.
python3 - "$repo_root/scripts/publish-release-manifest.py" "$manifest" <<'PY'
import hashlib
import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

publisher, manifest_path = sys.argv[1:]
payload = Path(manifest_path).read_bytes()
requests = []
uploaded = []

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def reply(self, status, value):
        body = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        requests.append(("GET", self.path))
        self.reply(200, {
            "tag_name": "v0.7.20", "draft": False, "prerelease": False,
            "body": "Existing release notes", "assets": uploaded,
            "upload_url": f"http://127.0.0.1:{self.server.server_port}/assets{{?name}}",
        })

    def do_POST(self):
        requests.append(("POST", self.path))
        assert self.path.startswith("/assets?name=")
        assert self.rfile.read(int(self.headers["Content-Length"])) == payload
        from urllib.parse import parse_qs, urlsplit
        name = parse_qs(urlsplit(self.path).query)["name"][0]
        asset = {"name": name, "state": "uploaded", "size": len(payload),
                 "digest": "sha256:" + hashlib.sha256(payload).hexdigest()}
        uploaded.append(asset)
        self.reply(201, asset)

server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
thread = threading.Thread(target=server.serve_forever, daemon=True)
thread.start()
try:
    env = dict(os.environ, GITHUB_API_URL=f"http://127.0.0.1:{server.server_port}",
               GITHUB_REPOSITORY="owner/repo", GITHUB_TOKEN="fixture",
               PIB_ENSURE_RELEASE="true", GITHUB_RUN_ID="123", GITHUB_RUN_ATTEMPT="1")
    result = subprocess.run([sys.executable, publisher, "v0.7.20", manifest_path],
                            env=env, text=True, capture_output=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "PIB_RELEASE_MANIFEST_UPLOAD=PASS" in result.stdout
    assert requests[0] == ("GET", "/repos/owner/repo/releases/tags/v0.7.20")
    assert len(requests) == 3 and requests[1][0] == "POST" and requests[2] == requests[0], requests
finally:
    server.shutdown()
    server.server_close()
    thread.join()
PY

echo 'E2 Raspberry Pi Imager release manifest checks passed.'
