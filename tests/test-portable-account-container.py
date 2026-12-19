#!/usr/bin/env python3
"""Exercise host resolution against real accounts in a disposable container."""
import base64
import importlib.util
import os
from pathlib import Path
import struct
import tempfile
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("host_settings", "/source/scripts/host-settings.py")
host = importlib.util.module_from_spec(spec)
spec.loader.exec_module(host)

with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)
    keys = root / "image.pub"
    raw = struct.pack(">I", 11) + b"ssh-ed25519" + struct.pack(">I", 32) + bytes(32)
    keys.write_bytes(b"ssh-ed25519 " + base64.b64encode(raw) + b" fixture\n")

    # The container has no host block devices. Supply storage identity only;
    # account and group lookup and public-key validation use the real system.
    def command(*args):
        if args[0] == "lsblk":
            return "abcd-1234"
        if args[0] == "findmnt":
            return "/dev/sda2"
        raise AssertionError(args)

    with patch.object(host, "command", command), patch.dict(os.environ, {"SUDO_USER": "imagebuilder"}):
        config = host.resolve("", "", "", str(keys), "abcd-1234", "")
        assert config["user"] == "imagebuilder" and config["group"] == "buildoperators"
        assert config["stage_root"] == "/home/imagebuilder/e2-stage"
        assert config["cache_root"] == "/home/imagebuilder/e2-stage/cache/downloads"
        host.validate(config)
        custom = host.resolve("imagebuilder", "/srv/test-stage", "/srv/test-cache",
                              str(keys), "abcd-1234", "/srv/test-data")
        assert custom["cache_root"] == "/srv/test-cache"
        for user in ("root", "missingbuilder"):
            try:
                host.resolve(user, "", "", str(keys), "abcd-1234", "")
            except (ValueError, KeyError):
                pass
            else:
                raise AssertionError("accepted " + user)
        host.render_tree("/source/recipe", root / "rendered", custom)
        payload = (root / "rendered/pib-e2-prepare-payload").read_text()
        assert '[[ "$root_source" == /dev/sda2 ]]' in payload
        assert "^/dev/nvme[" not in payload
        assert "/home/pib/.ssh/authorized_keys" in (root / "rendered/pib-e2-configure-base").read_text()
print("REAL_CONTAINER_ACCOUNT_RESOLUTION=PASS")
print("NON_DEFAULT_PATH_RENDER=PASS")
