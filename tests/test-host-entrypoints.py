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


    def test_helper_refresh_leaves_http_service_untouched(self):
        for name in ("update-pib-image-builder-helpers.sh", "update-pib-host-helpers-install.sh"):
            source = (ROOT / "scripts" / name).read_text(encoding="utf-8")
            self.assertNotIn("systemctl", source)
            self.assertNotIn("pib-image-http.service", source)
            self.assertNotIn("http-candidate-port", source)


if __name__ == "__main__":
    unittest.main()
