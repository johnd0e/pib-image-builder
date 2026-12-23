#!/usr/bin/env python3
"""Upload a verified Raspberry Pi Imager manifest without editing release metadata."""

from __future__ import annotations

import hashlib
import json
import uuid
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from urllib.parse import unquote, urlsplit


def fail(message: str) -> "NoReturn":
    raise SystemExit(f"Release manifest upload failed: {message}")


def request(method: str, url: str, token: str, data: bytes | None = None, content_type: str = "application/vnd.github+json"):
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "Content-Type": content_type,
        "User-Agent": "pib-image-builder-release-manifest",
    })
    try:
        with urllib.request.urlopen(req, timeout=60) as response:
            raw = response.read()
            return response.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as error:
        message = error.read().decode("utf-8", errors="replace")[:1200]
        return error.code, message


def validate_selection(images, selection):
    expected = selection.split(",")
    supported = {"pib4advanced", "pib4edu", "pib5advanced", "pib5edu", "pib5museum"}
    if not expected or len(set(expected)) != len(expected) or not set(expected) <= supported:
        fail("invalid expected variant selection")
    actual = []
    for image in images:
        filename = unquote(urlsplit(image["url"]).path.rsplit("/", 1)[-1])
        match = re.search(r"-(pib[45](?:advanced|edu|museum))\.img\.zst\Z", filename)
        if not match:
            fail("image URL does not identify a PIB variant")
        actual.append(match.group(1))
    if len(actual) != len(expected) or set(actual) != set(expected):
        fail("manifest variants do not match the requested selection")


def verify_asset(release, name, content):
    assets = [a for a in release.get("assets", []) if a.get("name") == name]
    digest = "sha256:" + hashlib.sha256(content).hexdigest()
    if (len(assets) != 1 or assets[0].get("state") != "uploaded"
            or assets[0].get("size") != len(content) or assets[0].get("digest") != digest):
        fail("release asset is missing or its size/SHA-256 does not match the manifest")


def main() -> None:
    if len(sys.argv) != 3:
        fail("Usage: publish-release-manifest.py TAG MANIFEST_PATH")
    tag, manifest_path = sys.argv[1:]
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag):
        fail("only stable vX.Y.Z releases are supported")
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    token = os.environ.get("GITHUB_TOKEN", "")
    if not repo or not token:
        fail("GITHUB_REPOSITORY and GITHUB_TOKEN are required")
    path = Path(manifest_path)
    if not path.is_file() or path.stat().st_size > 1024 * 1024:
        fail("manifest is missing or larger than 1 MiB")
    content = path.read_bytes()
    try:
        manifest = json.loads(content)
    except json.JSONDecodeError as error:
        fail(f"manifest JSON is invalid: {error}")
    # The release tag is checked below, after loading the release object.
    imager = manifest.get("imager")
    images = manifest.get("os_list")
    if not isinstance(images, list) or not images or any(
        not isinstance(item, dict)
        or item.get("init_format") != "cloudinit-rpi"
        or not isinstance(item.get("url"), str)
        or not item["url"].startswith(("http://", "https://"))
        or not isinstance(item.get("image_download_sha256"), str)
        or not re.fullmatch(r"[0-9a-f]{64}", item["image_download_sha256"])
        or not isinstance(item.get("extract_sha256"), str)
        or not re.fullmatch(r"[0-9a-f]{64}", item["extract_sha256"])
        or not isinstance(item.get("image_download_size"), int)
        or item["image_download_size"] <= 0
        or not isinstance(item.get("extract_size"), int)
        or item["extract_size"] <= 0
        or not isinstance(item.get("name"), str)
        or not isinstance(item.get("description"), str)
        or not item["description"].strip()
        or item.get("pib_preflight") != "PASS"
        for item in images
    ):
        fail("manifest has no verified Raspberry Pi Imager image entries")
    if not isinstance(imager, dict) or not isinstance(imager.get("devices"), list) or not imager["devices"]:
        fail("manifest has no Raspberry Pi Imager device definitions")

    if not all(item["name"].endswith(f"— {tag}") for item in images):
        fail("manifest image version does not match the target release tag")

    if os.environ.get("PIB_EXPECTED_VARIANTS"):
        validate_selection(images, os.environ["PIB_EXPECTED_VARIANTS"])

    api = os.environ.get("GITHUB_API_URL", "https://api.github.com").rstrip("/")
    repo_path = urllib.parse.quote(repo, safe="/")
    tag_path = urllib.parse.quote(tag, safe="")
    status, release = request("GET", f"{api}/repos/{repo_path}/releases/tags/{tag_path}", token)
    if status == 404 and os.environ.get("PIB_ENSURE_RELEASE") == "true":
        # A tag push can precede creation of its GitHub Release.
        status, release = request(
            "POST", f"{api}/repos/{repo_path}/releases", token,
            data=json.dumps({"tag_name": tag, "name": tag, "draft": False, "prerelease": False}).encode("utf-8"),
            content_type="application/json",
        )
        if status == 422:
            status, release = request("GET", f"{api}/repos/{repo_path}/releases/tags/{tag_path}", token)
        if status == 201:
            print(f"PIB_RELEASE_CREATED=PASS tag={tag}")
            status = 200
    if status != 200 or not isinstance(release, dict) or release.get("draft") or release.get("prerelease"):
        fail(f"target must be a published stable release: HTTP {status} {release}")
    if release.get("tag_name") != tag or not release.get("upload_url"):
        fail("GitHub release response does not match the requested tag or lacks an asset upload URL")

    prefixes = {"pib4advanced", "pib4edu", "pib5advanced", "pib5edu", "pib5museum", "pib-multi"}
    if path.name not in {f"{prefix}-{tag}.rpi-imager-manifest" for prefix in prefixes}:
        fail("manifest filename must contain the variant and release version")
    name = path.name
    upload_base = release["upload_url"].split("{", 1)[0]
    upload_url = f"{upload_base}?{urllib.parse.urlencode({'name': name})}"
    matches = [a for a in release.get("assets", []) if a.get("name") == name]
    if len(matches) > 1:
        fail("multiple matching release assets")
    backup_url = None
    if matches:
        existing = matches[0]
        if existing.get("digest") == "sha256:" + hashlib.sha256(content).hexdigest():
            verify_asset(release, name, content)
            print(f"PIB_RELEASE_MANIFEST_UPLOAD=PASS tag={tag} name={name} bytes={len(content)} unchanged=true")
            print("PIB_RELEASE_METADATA_EDITED=NO")
            return
        if os.environ.get("PIB_REPLACE_MANIFEST") != "true":
            fail("matching asset already exists; explicit replacement is required")
        asset_id = existing.get("id")
        if type(asset_id) is not int or asset_id <= 0:
            fail("existing asset has no valid ID")
        backup_url = f"{api}/repos/{repo_path}/releases/assets/{asset_id}"
        backup_name = name + ".backup-" + uuid.uuid4().hex
        status, renamed = request("PATCH", backup_url, token,
            data=json.dumps({"name": backup_name}).encode(), content_type="application/json")
        if status != 200 or not isinstance(renamed, dict) or renamed.get("name") != backup_name:
            fail(f"could not preserve existing asset: HTTP {status} {renamed}")
    try:
        status, asset = request("POST", upload_url, token, data=content, content_type="application/octet-stream")
        if status not in (200, 201) or not isinstance(asset, dict) or asset.get("state") != "uploaded" or asset.get("size") != len(content):
            raise RuntimeError(f"GitHub did not confirm a complete asset upload: HTTP {status} {asset}")
    except Exception as error:
        if backup_url:
            try:
                status, restored = request("PATCH", backup_url, token,
                    data=json.dumps({"name": name}).encode(), content_type="application/json")
                if status != 200 or not isinstance(restored, dict) or restored.get("name") != name:
                    fail(f"upload failed ({error}); backup retained, restore failed: HTTP {status} {restored}")
            except Exception as restore_error:
                fail(f"upload failed ({error}); inspect backup {backup_url}: {restore_error}")
        fail(str(error))
    status, published = request("GET", f"{api}/repos/{repo_path}/releases/tags/{tag_path}", token)
    if status != 200 or not isinstance(published, dict) or published.get("tag_name") != tag:
        fail(f"could not verify published release: HTTP {status}; backup retained: {backup_url}")
    verify_asset(published, name, content)
    if backup_url:
        try:
            status, detail = request("DELETE", backup_url, token)
            if status != 204:
                print(f"PIB_RELEASE_BACKUP_RETAINED={backup_url} HTTP {status}")
        except Exception as error:
            print(f"PIB_RELEASE_BACKUP_RETAINED={backup_url} {error}")
    print(f"PIB_RELEASE_MANIFEST_UPLOAD=PASS tag={tag} name={name} bytes={len(content)} url={asset.get('browser_download_url', '')}")
    print("PIB_RELEASE_METADATA_EDITED=NO")


if __name__ == "__main__":
    main()
