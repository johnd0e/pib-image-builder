#!/usr/bin/env python3
"""Check host path migration without changing an installed host."""
import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("host", ROOT / "scripts/host-settings.py")
host = importlib.util.module_from_spec(spec)
spec.loader.exec_module(host)


class HostPaths(unittest.TestCase):
    def test_existing_implicit_http_path_is_preserved(self):
        old = dict(schema_version=1, user="operator", group="builders", home="/home/operator",
                   stage_root="/home/operator/e2-stage", cache_root="/srv/cache",
                   data_root="/var/lib/pib-image-build/e2", authorized_keys="/srv/keys",
                   root_device="/dev/sda2", root_partuuid="abcd-1234",
                   stage_device="/dev/sda2", cache_device="/dev/sdb1", data_device="/dev/sda2")
        migrated = host.upgrade_config(old)
        self.assertEqual(migrated["http_state_root"], "/home/operator/.local/state/pib-e2-image-http")
        for key in old:
            self.assertEqual(migrated[key], old[key])
        self.assertEqual(host.upgrade_config(migrated), migrated)
        self.assertNotIn("http_state_root", old)

    def test_explicit_http_path_is_preserved(self):
        config = dict(home="/home/operator", http_state_root="/srv/publication")
        self.assertEqual(host.upgrade_config(config), config)


if __name__ == "__main__":
    unittest.main()
