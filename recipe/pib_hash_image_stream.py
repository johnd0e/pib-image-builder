#!/usr/bin/env python3
"""Forward binary stdin while computing a bounded SHA-256 and byte count."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

CHUNK = 1024 * 1024


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-size", type=int)
    parser.add_argument("--result", required=True, type=Path)
    args = parser.parse_args()
    if args.expected_size is not None and args.expected_size < 0:
        parser.error("expected size must be nonnegative")
    digest = hashlib.sha256()
    count = 0
    source, destination = sys.stdin.buffer, sys.stdout.buffer
    while True:
        chunk = source.read(CHUNK)
        if not chunk:
            break
        if args.expected_size is not None and count + len(chunk) > args.expected_size:
            raise ValueError("input exceeds expected size")
        written = destination.write(chunk)
        if written != len(chunk):
            raise OSError("short output write")
        digest.update(chunk)
        count += len(chunk)
    if args.expected_size is not None and count != args.expected_size:
        raise ValueError("input shorter than expected size")
    destination.flush()
    result = {"size_bytes": count, "sha256": digest.hexdigest()}
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=args.result.parent,
                                         prefix=".stream-result-", delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(result, handle, sort_keys=True)
            handle.write("\n")
        os.replace(temporary, args.result)
        temporary = None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        print(f"stream hash failed: {error}", file=sys.stderr)
        # Prevent a second flush error from hiding the original failure.
        try:
            sys.stdout.close()
        except OSError:
            pass
        raise SystemExit(1)
