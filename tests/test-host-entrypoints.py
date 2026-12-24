import os
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class HostEntrypoints(unittest.TestCase):
    def test_bootstrap_uses_rendered_installer(self):
        source = (ROOT / "scripts/bootstrap-pib-image-builder.sh").read_text(encoding="utf-8")
        self.assertIn('"$project/scripts/bootstrap-pib-host-install.sh"', source)
        self.assertIn('bash "$temporary/tree/scripts/bootstrap-pib-host-install.sh"', source)

    def test_refresh_has_one_lock_and_leaves_http_untouched(self):
        source = (ROOT / "scripts/update-pib-image-builder-helpers.sh").read_text(encoding="utf-8")
        self.assertEqual(source.count('exec 8<>'), 1)
        self.assertEqual(source.count('flock -w 600 8'), 1)
        self.assertNotIn("systemctl", source)
        self.assertNotIn("pib-image-http.service", source)
        self.assertNotIn("PIB_HOST_REFRESH_LOCK_FD", source)


    def test_refresh_success_report_uses_validated_identity(self):
        source = (ROOT / "scripts/update-pib-image-builder-helpers.sh").read_text(encoding="utf-8")
        report = next(line for line in source.splitlines() if "PIB_HOST_HELPERS_UPDATE=PASS" in line)
        env = dict(os.environ, device="/dev/test", expected="abcd-1234")
        env.pop("root_source", None)
        env.pop("actual_partuuid", None)
        result = subprocess.run(["bash", "-eu", "-c", report], env=env, text=True,
                                capture_output=True, check=True)
        self.assertIn("PIB_HOST_HELPERS_UPDATE=PASS root=/dev/test partuuid=abcd-1234", result.stdout)


if __name__ == "__main__":
    unittest.main()
