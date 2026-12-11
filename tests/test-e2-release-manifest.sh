#!/usr/bin/env bash
set -Eeuo pipefail

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
workflow="$repo_root/.github/workflows/pib-image-builder.yml"
grep -Fq 'python3 "$PIB_E2_RECIPE_DIR/pib-e2-ci-image-http-server" publish "$PIB_RUN_ID" "$PIB_VARIANT"' "$workflow" \
  || { echo 'Workflow must invoke the Imager publisher with Python.' >&2; exit 1; }
if grep -Fq 'bash "$PIB_E2_RECIPE_DIR/pib-e2-ci-image-http-server" publish' "$workflow"; then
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

PIB_E2_RUNS_ROOT="$temporary/runs" \
PIB_E2_LOGS_ROOT="$temporary/logs" \
PIB_E2_CANDIDATE_ROOT="$temporary/candidates" \
PIB_E2_IMAGER_BASE_URL='http://192.168.1.78:8765' \
RUNNER_TEMP="$output_dir" \
GITHUB_REPOSITORY='johnd0e/pib-image-builder' \
GITHUB_SERVER_URL='https://github.com' \
GITHUB_RUN_ID='987654321' \
python3 "$repo_root/scripts/create-release-manifest.py" "$run_id" "$variant"

manifest="$output_dir/pib-image-manifest-$run_id.json"
python3 - "$manifest" "$run_id" "$image_name" "$image_sha" "$raw_sha" <<'PY'
import json, sys
from pathlib import Path
manifest_path, run_id, filename, compressed_sha, raw_sha = sys.argv[1:]
manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
assert manifest["run_id"] == run_id
assert manifest["imager_catalog_url"] == "http://192.168.1.78:8765/os-list.json"
image, = manifest["images"]
assert image["file"] == filename
assert image["download_url"] == "http://192.168.1.78:8765/v/" + run_id + "/pib-image%20test%23.img.zst"
assert image["compressed_sha256"] == compressed_sha
assert image["image_sha256"] == raw_sha
PY

python3 - "$temporary/manifest-without-links.json" <<'PY'
import json, sys
from pathlib import Path
Path(sys.argv[1]).write_text(json.dumps({
    "repository": "johnd0e/pib-image-builder",
    "software_version": "v0.7.20",
    "images": [{"build_preflight": "PASS"}],
}), encoding="utf-8")
PY
if GITHUB_REPOSITORY='johnd0e/pib-image-builder' GITHUB_TOKEN='test-token' \
  python3 "$repo_root/scripts/publish-release-manifest.py" v0.7.20 "$temporary/manifest-without-links.json" >/dev/null 2>&1; then
  echo 'Release manifest publisher accepted a manifest without image/catalog links.' >&2
  exit 1
fi

python3 - "$repo_root/scripts/publish-release-manifest.py" "$temporary/manifest-with-links.json" <<'PY'
import json
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

publisher, manifest_path = sys.argv[1:]
manifest = {
    "repository": "johnd0e/pib-image-builder",
    "software_version": "v0.7.20",
    "images": [{
        "build_preflight": "PASS",
        "download_url": "http://192.168.1.78:8765/v/run/image.img.zst",
    }],
    "imager_catalog_url": "http://192.168.1.78:8765/os-list.json",
}
Path(manifest_path).write_text(json.dumps(manifest), encoding="utf-8")
requests = []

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
            "upload_url": f"http://127.0.0.1:{self.server.server_port}/uploads/123/assets{{?name,label}}",
        })

    def do_POST(self):
        requests.append(("POST", self.path))
        query = parse_qs(urlsplit(self.path).query)
        payload = self.rfile.read(int(self.headers["Content-Length"]))
        assert query["name"] == ["pib-image-manifest-v0.7.20-run-987654321-attempt-1.json"]
        assert json.loads(payload) == manifest
        self.send_json(201, {"state": "uploaded", "size": len(payload), "browser_download_url": "https://github.com/asset"})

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
        ("POST", "/uploads/123/assets?name=pib-image-manifest-v0.7.20-run-987654321-attempt-1.json"),
    ], requests
finally:
    server.shutdown()
    server.server_close()
    thread.join()
PY

echo 'E2 release manifest link checks passed.'
