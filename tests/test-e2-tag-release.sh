#!/usr/bin/env bash
set -Eeuo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
workflow="$root/.github/workflows/pib-image-builder.yml"
grep -Fq "tags: ['v*']" "$workflow"
grep -Fq "github.event_name == 'push'" "$workflow"
grep -Fq "PIB_ENSURE_RELEASE:" "$workflow"
request="$(bash "$root/scripts/resolve-build-request.sh" push v1.2.3 '' '' pib4edu '')"
grep -Fxq 'variant=pib4edu,pib5edu' <<<"$request"
grep -Fxq 'version=v1.2.3' <<<"$request"
grep -Fxq 'release=true' <<<"$request"
if bash "$root/scripts/resolve-build-request.sh" push v1.2.3-rc1 '' '' '' '' >/dev/null 2>&1; then
  echo 'Automatic release accepted a non-stable tag' >&2
  exit 1
fi

python3 - "$root/scripts/publish-release-manifest.py" <<'PY'
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

publisher = sys.argv[1]
requests = []
state = {"exists": False, "asset": None}

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def reply(self, status, value):
        data = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def release(self):
        return {"tag_name": "v1.2.3", "draft": False, "prerelease": False,
                "body": "Existing notes", "assets": [{"id": 42, "name": "other.txt"}] + ([state["asset"]] if state["asset"] else []),
                "upload_url": f"http://127.0.0.1:{self.server.server_port}/upload{{?name}}"}

    def do_GET(self):
        requests.append(("GET", self.path))
        self.reply(200, self.release()) if state["exists"] else self.reply(404, {})

    def do_POST(self):
        data = self.rfile.read(int(self.headers["Content-Length"]))
        requests.append(("POST", urlsplit(self.path).path))
        if self.path.endswith("/releases"):
            assert json.loads(data) == {"tag_name": "v1.2.3", "name": "v1.2.3", "draft": False, "prerelease": False}
            state["exists"] = True
            self.reply(201, self.release())
        else:
            assert self.path.startswith("/upload?name=")
            from urllib.parse import parse_qs
            state["asset"] = {"name": parse_qs(urlsplit(self.path).query)["name"][0], "state": "uploaded",
                              "size": len(data), "digest": "sha256:" + hashlib.sha256(data).hexdigest()}
            self.reply(201, state["asset"])

server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
thread = threading.Thread(target=server.serve_forever, daemon=True)
thread.start()
try:
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "pib5edu-v1.2.3.rpi-imager-manifest"
        path.write_text(json.dumps({"imager": {"devices": [{"tags": ["pi5-64bit"]}]},
            "os_list": [{"name": "PIB — v1.2.3", "description": "Configure network and SSH in Imager. Leave username and password blank.", "pib_preflight": "PASS",
            "init_format": "cloudinit-rpi", "url": "http://192.168.1.78:8765/image",
            "image_download_sha256": "a" * 64, "extract_sha256": "b" * 64,
            "image_download_size": 100, "extract_size": 200}]}), encoding="utf-8")
        env = {**os.environ, "GITHUB_API_URL": f"http://127.0.0.1:{server.server_port}",
               "GITHUB_REPOSITORY": "owner/repo", "GITHUB_TOKEN": "fixture",
               "PIB_ENSURE_RELEASE": "true", "GITHUB_RUN_ID": "123"}
        requests.clear()
        rejected = subprocess.run([sys.executable, publisher, "v1.2.4", str(path)], env=env, capture_output=True, text=True)
        assert rejected.returncode != 0 and not requests, rejected.stdout + rejected.stderr
        for existing in (False, True):
            state["exists"] = existing
            state["asset"] = None
            requests.clear()
            result = subprocess.run([sys.executable, publisher, "v1.2.3", str(path)], env=env, capture_output=True, text=True)
            assert result.returncode == 0, result.stdout + result.stderr
            assert "PIB_RELEASE_MANIFEST_UPLOAD=PASS" in result.stdout
            assert ("PIB_RELEASE_CREATED=PASS" in result.stdout) == (not existing)
            expected = [("GET", "/repos/owner/repo/releases/tags/v1.2.3")]
            if not existing:
                expected.append(("POST", "/repos/owner/repo/releases"))
            expected.append(("POST", "/upload"))
            expected.append(("GET", "/repos/owner/repo/releases/tags/v1.2.3"))
            assert requests == expected, requests
finally:
    server.shutdown()
    server.server_close()
    thread.join()
PY
echo 'Automatic tag release checks passed.'
