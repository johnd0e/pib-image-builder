import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class HostEntrypoints(unittest.TestCase):
    def test_rendered_helpers_are_distinct_from_public_entrypoints(self):
        for outer, inner in (
            ("bootstrap-pib-image-builder.sh", "bootstrap-pib-host-install.sh"),
            ("update-pib-image-builder-helpers.sh", "update-pib-host-helpers-install.sh"),
        ):
            with self.subTest(outer=outer):
                source = (ROOT / "scripts" / outer).read_text(encoding="utf-8")
                self.assertIn(f'"$project/scripts/{inner}" "$temporary/tree/scripts/{inner}"', source)
                self.assertIn(f'bash "$temporary/tree/scripts/{inner}"', source)
                self.assertNotIn(f'bash "$temporary/tree/scripts/{outer}"', source)


    def test_http_policy_checked_before_install_and_restart(self):
        outer = (ROOT / "scripts/update-pib-image-builder-helpers.sh").read_text()
        inner = (ROOT / "scripts/update-pib-host-helpers-install.sh").read_text()
        self.assertLess(outer.index('host-settings.py" http-candidate-port'), outer.index('settings_source='))
        self.assertLess(inner.index('pib-host-settings http-candidate-port'), inner.index('systemctl restart pib-image-http.service'))


if __name__ == "__main__":
    unittest.main()
