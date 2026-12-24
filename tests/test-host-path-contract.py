#!/usr/bin/env python3
"""Check host path migration without changing an installed host."""
import importlib.util
from pathlib import Path
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch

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
        with self.assertRaisesRegex(ValueError, "verified HTTP filesystem"):
            host.upgrade_config(old)
        migrated = host.upgrade_config(old, "/dev/sdb1")
        self.assertEqual(migrated["http_state_root"], "/home/operator/.local/state/pib-e2-image-http")
        self.assertEqual(migrated["http_device"], "/dev/sdb1")
        for key in old:
            self.assertEqual(migrated[key], old[key])
        self.assertEqual(host.upgrade_config(migrated), migrated)
        self.assertNotIn("http_state_root", old)

    def test_explicit_http_path_is_preserved(self):
        config = dict(home="/home/operator", http_state_root="/srv/publication", root_device="/dev/sda2", http_device="/dev/sdb1")
        self.assertEqual(host.upgrade_config(config), config)


    def test_host_bindings_do_not_rewrite_configured_or_image_paths(self):
        config = dict(stage_root="/var/lib/pib-image-build/data/stage",
                      data_root="/srv/custom-data", root_device="/dev/sda2",
                      root_partuuid="abcd-1234")
        source = "stage='/home/pib/pib-image-stage'; data='/var/lib/pib-image-build/data'; image='/home/pib/app'"
        result = host.bind_host_paths(source, "pib-build-worker", config)
        self.assertIn("stage='/var/lib/pib-image-build/data/stage'", result)
        self.assertIn("data='/srv/custom-data'", result)
        self.assertIn("image='/home/pib/app'", result)
        with self.assertRaisesRegex(ValueError, "undeclared host path"):
            host.bind_host_paths(source, "unknown-helper", config)

    def test_http_port_uses_service_environment(self):
        def service_command(port, files="", unset=""):
            return lambda *args: {"EnvironmentFiles": files, "UnsetEnvironment": unset,
                                  "Environment": "PIB_IMAGE_HTTP_PORT=" + port}[args[-2]]
        with patch.object(host, "command", side_effect=service_command("9123")):
            self.assertEqual(host.http_port(), 9123)
        for settings in (service_command("70000"), service_command("9123", files="/etc/secret"),
                         service_command("9123", unset="PIB_IMAGE_HTTP_PORT")):
            with patch.object(host, "command", side_effect=settings), self.assertRaises(ValueError):
                host.http_port()

    def test_http_candidate_rejects_overrides_before_install(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            unit = root / "candidate.service"
            unit.write_text("[Service]\nEnvironment=PIB_IMAGE_HTTP_PORT=9123\n")
            with patch.object(host, "command", return_value=str(root)):
                self.assertEqual(host.http_candidate_port(unit), 9123)
                for name in ("service.d", "pib-.service.d", "pib-image-.service.d",
                             "pib-image-http.service.d", "pib-image-http.service"):
                    override = root / name
                    override.mkdir()
                    if name.endswith(".d"):
                        self.assertEqual(host.http_candidate_port(unit), 9123)
                        (override / "10-test.conf").write_text("[Service]\nEnvironment=PIB_IMAGE_HTTP_PORT=9234\n")
                        if name == "pib-image-http.service.d":
                            self.assertEqual(host.http_candidate_port(unit), 9234)
                        else:
                            with self.assertRaisesRegex(ValueError, "manual review"):
                                host.http_candidate_port(unit)
                        (override / "10-test.conf").unlink()
                        override.rmdir()
                    else:
                        with self.assertRaisesRegex(ValueError, "manual review"):
                            host.http_candidate_port(unit)
                        override.rmdir()
                for directive in ("EnvironmentFile=/etc/example", "UnsetEnvironment=PIB_IMAGE_HTTP_PORT",
                                  "PassEnvironment=PIB_IMAGE_HTTP_PORT", "Environment=PIB_IMAGE_HTTP_PORT=70000"):
                    unit.write_text("[Service]\n" + directive + "\n")
                    with self.assertRaises(ValueError):
                        host.http_candidate_port(unit)

    def test_http_candidate_ignores_hidden_and_shadowed_dropins(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            unit = root / "candidate.service"
            unit.write_text("[Service]\nEnvironment=PIB_IMAGE_HTTP_PORT=9123\n")
            generic = root / "service.d"
            specific = root / "pib-image-http.service.d"
            generic.mkdir()
            specific.mkdir()
            (generic / "10-port.conf").write_text("[Service]\nEnvironmentFile=/bad\n")
            (specific / "10-port.conf").write_text("[Service]\nEnvironment=PIB_IMAGE_HTTP_PORT=9234\n")
            (specific / ".backup.conf").write_text("[Service]\nEnvironmentFile=/bad\n")
            with patch.object(host, "command", return_value=str(root)):
                self.assertEqual(host.http_candidate_port(unit), 9234)

    def test_storage_checks_configured_http_device_and_access(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = {"user": "operator"}
            for name in ("stage", "cache", "data", "http"):
                path = root / name
                path.mkdir()
                config[name + ("_state_root" if name == "http" else "_root")] = str(path)
                config[name + "_device"] = "/dev/" + name
            def device(path):
                return "/dev/" + Path(path).name
            with patch.object(host, "storage_device", side_effect=device), \
                 patch.object(host, "require_owner"), \
                 patch.object(host, "require_writable") as writable:
                host.check_storage(config)
                self.assertEqual(writable.call_count, 4)
                config["http_device"] = "/dev/other"
                with self.assertRaisesRegex(ValueError, "HTTP state filesystem changed"):
                    host.check_storage(config)

    def test_storage_refuses_http_file(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = {"user": "operator"}
            for name in ("stage", "cache", "data"):
                path = root / name
                path.mkdir()
                config[name + "_root"] = str(path)
                config[name + "_device"] = "/dev/test"
            http = root / "http"
            http.write_text("not a directory")
            config.update(http_state_root=str(http), http_device="/dev/test")
            with patch.object(host, "storage_device", return_value="/dev/test"), \
                 patch.object(host, "require_owner"), patch.object(host, "require_writable"):
                with self.assertRaisesRegex(ValueError, "HTTP state directory"):
                    host.check_storage(config)


if __name__ == "__main__":
    unittest.main()
