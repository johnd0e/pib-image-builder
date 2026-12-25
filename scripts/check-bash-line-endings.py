#!/usr/bin/env python3
"""Check the stored Git bytes of Bash scripts, including extensionless scripts."""
import io
import os
import re
import subprocess
import sys


def valid_bash(data):
    return b"\r" not in data and data.endswith(b"\n")


def bash_shebang(first):
    return re.match(
        rb"^#![ \t]*(?:(?:[^ \t\r\n]*/)?bash|(?:[^ \t\r\n]*/)?env(?:[ \t]+-S)?[ \t]+bash)(?:[ \t\r]|$)",
        first,
    ) is not None


def main():
    root = subprocess.check_output(["git", "rev-parse", "--show-toplevel"]).rstrip(b"\r\n")
    os.chdir(os.fsdecode(root))
    entries = subprocess.check_output(["git", "ls-files", "--stage", "-z"])
    files = []
    for entry in entries.split(b"\0"):
        if not entry:
            continue
        metadata, name = entry.split(b"\t", 1)
        mode, oid, stage = metadata.split()
        if stage != b"0":
            raise SystemExit("Unmerged Git index")
        if mode in (b"100644", b"100755"):
            files.append((oid, name))
    batch = subprocess.run(["git", "cat-file", "--batch"],
                           input=b"".join(oid + b"\n" for oid, _ in files),
                           stdout=subprocess.PIPE, check=True).stdout
    stream = io.BytesIO(batch)
    failures = []
    count = 0
    for oid, name in files:
        header = stream.readline().split()
        if len(header) != 3 or header[0] != oid or header[1] != b"blob":
            raise SystemExit("Cannot read Git blob")
        data = stream.read(int(header[2]))
        if stream.read(1) != b"\n":
            raise SystemExit("Invalid Git batch response")
        first = data.split(b"\n", 1)[0]
        if name.endswith(b".sh") or bash_shebang(first):
            count += 1
            if not valid_bash(data):
                failures.append(name.decode(errors="replace"))
    if failures:
        print("Bash files require LF-only bytes and a final LF:", *failures, sep="\n", file=sys.stderr)
        return 1
    if not count:
        raise SystemExit("No Bash files found")
    print(f"BASH_INDEX_BYTES=PASS files={count}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
