#!/usr/bin/env python3
"""Exercise hardlink ownership in a private temporary directory as root."""
import os
import pwd
import subprocess
import tempfile
from pathlib import Path


def main():
    if os.geteuid() != 0:
        raise SystemExit("Run in an isolated Linux test environment as root")
    account = pwd.getpwnam("nobody")
    with tempfile.TemporaryDirectory(prefix="pib-hardlink-owner-") as tmp:
        root = Path(tmp)
        root.chmod(0o755)
        cache = root / "cache"
        cache.mkdir(mode=0o755)
        run = root / "run"
        run.mkdir()
        os.chown(run, account.pw_uid, account.pw_gid)
        raw = cache / "raw"
        raw.write_bytes(b"private test input")
        raw.chmod(0o444)
        alias = run / "base.img"
        os.link(raw, alias)
        assert os.path.samestat(raw.stat(), alias.stat())
        code = """import os, sys
p = sys.argv[1]
for action in (lambda: os.chmod(p, 0o644), lambda: os.open(p, os.O_WRONLY)):
    try:
        action()
    except PermissionError:
        pass
    else:
        raise SystemExit('unexpected write authority')
print('UNPRIVILEGED_WRITE_DENIED')
"""
        subprocess.run(["runuser", "-u", "nobody", "--", "python3", "-c",
                        code, str(alias)], check=True)
        raw.unlink()
        assert alias.read_bytes() == b"private test input"
        subprocess.run(["runuser", "-u", "nobody", "--", "rm", str(alias)],
                       check=True)
        assert not alias.exists()
        print("OWNERSHIP_HARDLINK_PROBE=PASS")


if __name__ == "__main__":
    main()
