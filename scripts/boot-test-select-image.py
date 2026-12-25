#!/usr/bin/env python3
"""Select the single verified candidate manifest for a build run."""
import argparse
import hashlib
import json
from pathlib import Path
import re

def select(root, run_id):
    if not re.fullmatch(r"[0-9]{8}T[0-9]{6}Z-v[0-9]+\.[0-9]+\.[0-9]+-[0-9]+", run_id):
        raise ValueError("Invalid run ID")
    manifests = list((root / run_id).glob("*.img.zst.manifest.json"))
    if len(manifests) != 1:
        raise ValueError("Expected exactly one candidate manifest")
    manifest = manifests[0]
    expected = manifest.with_name(manifest.name + ".sha256").read_text().split()[0]
    if not re.fullmatch(r"[0-9a-f]{64}", expected) or hashlib.sha256(manifest.read_bytes()).hexdigest() != expected:
        raise ValueError("Manifest checksum mismatch")
    data = json.loads(manifest.read_text())
    artifact = data["artifact"]
    name, digest = artifact["path"], artifact["sha256"]
    if (data.get("run_id") != run_id or data.get("preflight") != "PASS"
            or artifact.get("format") != "zstd-compressed raw disk image"
            or name != manifest.name.removesuffix(".manifest.json")
            or "/" in name or "\\" in name or not re.fullmatch(r"[0-9a-f]{64}", digest)):
        raise ValueError("Invalid candidate manifest")
    image = manifest.parent / name
    if not image.is_file() or image.stat().st_size != artifact["size_bytes"]:
        raise ValueError("Candidate size mismatch")
    return image, digest

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    try:
        image, digest = select(args.root, args.run_id)
        print(f"{image}\t{digest}")
    except (ValueError, KeyError, OSError, IndexError) as error:
        parser.exit(1, f"Candidate selection failed: {error}\n")
