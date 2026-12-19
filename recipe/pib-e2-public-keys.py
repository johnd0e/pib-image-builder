#!/usr/bin/env python3
"""Validate an Ed25519 public authorized-keys file before copying it into an image."""
import base64
import binascii
from pathlib import Path
import struct
import sys


def validate(data):
    if len(data) > 1024 * 1024 or b"PRIVATE KEY" in data or b"\x00" in data:
        raise ValueError("unexpected key file content")
    count = 0
    for line in data.splitlines():
        line = line.strip()
        if not line or line.startswith(b"#"):
            continue
        fields = line.split()
        if len(fields) < 2 or fields[0] != b"ssh-ed25519":
            raise ValueError("expected an Ed25519 public key on every non-comment line")
        raw = base64.b64decode(fields[1], validate=True)
        if len(raw) != 51 or struct.unpack(">I", raw[:4])[0] != 11 or raw[4:15] != b"ssh-ed25519" or struct.unpack(">I", raw[15:19])[0] != 32:
            raise ValueError("invalid Ed25519 public key encoding")
        count += 1
    if not count:
        raise ValueError("no public keys found")
    return data


if __name__ == "__main__":
    try:
        if len(sys.argv) != 2:
            raise ValueError("provide a public-key file")
        with Path(sys.argv[1]).open("rb") as stream:
            data = stream.read(1024 * 1024 + 1)
        sys.stdout.buffer.write(validate(data))
    except (OSError, ValueError, binascii.Error, struct.error) as error:
        sys.exit(f"PUBLIC_KEYS_INVALID: {error}")
