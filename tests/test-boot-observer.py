#!/usr/bin/env python3
"""Exercise the guest observer with disposable paths and stub commands."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

@unittest.skipUnless(sys.platform == "linux", "Linux shell fixture required")
class ObserverTests(unittest.TestCase):
    def test_completed_and_http_failure(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in ("state", "bin", "opt", "lib", "usb", "tools"):
                (root / name).mkdir()
            (root / "state/firstboot-complete").write_text("ready")
            for name in ("first-boot", "dispatcher"):
                path = root / "bin" / name
                path.touch()
                path.chmod(0o755)
            observer = (ROOT / "scripts/boot-test-guest-observer.sh").read_text()
            replacements = {
                "/var/lib/pib-image": str(root / "state"),
                "/usr/local/sbin/pib-first-boot": str(root / "bin/first-boot"),
                "/etc/NetworkManager/dispatcher.d/99-pib-update-ip": str(root / "bin/dispatcher"),
                "/opt/pib-image": str(root / "opt"),
                "/usr/local/lib/pib-image": str(root / "lib"),
                "/dev/bus/usb": str(root / "usb"),
                "/etc/systemd/system/pib-first-boot.service": str(root / "unit"),
                "@SECONDS@": "5",
            }
            for before, after in replacements.items():
                observer = observer.replace(before, after)
            script = root / "observer.sh"
            script.write_text(observer)
            stubs = {
                "systemctl": "\n".join([
                    "#!/bin/bash", 'case "$*" in',
                    '  *FragmentPath*) echo "$TEST_ROOT/unit";;',
                    '  *ExecStart*) echo "$TEST_ROOT/bin/first-boot";;',
                    '  *SubState*) echo exited;;',
                    '  *ExecMainStatus*) echo 0;;',
                    '  *) exit 0;;', "esac", ""]),
                "curl": '#!/bin/bash\necho "${HTTP_CODE_TEST:-200}"\n',
                "docker": '#!/bin/bash\necho container-id\n',
            }
            for name, body in stubs.items():
                path = root / "tools" / name
                path.write_text(body)
                path.chmod(0o755)
            env = dict(os.environ, PATH=str(root / "tools") + os.pathsep + os.environ["PATH"],
                       TEST_ROOT=str(root))
            result = subprocess.run(["bash", str(script)], env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("PIB_BOOT_TEST=PASS", result.stdout)
            env["HTTP_CODE_TEST"] = "302"
            result = subprocess.run(["bash", str(script)], env=env, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("PIB_BOOT_TEST=CEREBRA_HTTP_FAILED", result.stdout)

if __name__ == "__main__":
    unittest.main()
