#!/usr/bin/env python3
"""Test the first-start display with representative technical log lines."""
import runpy
import unittest
from pathlib import Path

display = runpy.run_path(str(Path(__file__).resolve().parents[1] / "recipe/pib-firstboot-display"))


class DisplayTest(unittest.TestCase):
    def test_elapsed(self):
        elapsed = display["elapsed_text"]
        self.assertEqual(elapsed(0), "00:00")
        self.assertEqual(elapsed(923), "15:23")
        self.assertEqual(elapsed(3661), "01:01:01")

    def test_names(self):
        label = display["image_label"]
        self.assertEqual(label("ghcr.io/home-assistant/home-assistant:stable"), "Home Assistant")
        self.assertEqual(label("ghcr.io/pib-rocks/pib-backend-flask-app:v0.7.23"), "PIB API")
        self.assertIsNone(label("sha256:" + "a" * 64))

    def test_progress_waits_before_first_image(self):
        ref = "ghcr.io/pib-rocks/cerebra:v0.7.23"
        progress = display["Progress"]([ref])
        progress.consume("Stage: importing local Docker images.")
        screen = "\n".join(progress.lines(185))
        self.assertIn("03:05", screen)
        self.assertIn("Waiting for the first image", screen)
        self.assertIn("0 of 1", screen)
        progress.consume("OCI_IMAGE_METADATA=FAIL expected_id=sha256:" + "a" * 64)
        progress.consume("PIB_FIRSTBOOT_METRIC_V1 kind=verify boot=abc attempt=abc "
                         "ref=" + ref + " state=success seconds=1.25 exit=0")
        self.assertNotIn("METRIC", "\n".join(progress.lines(185)))
        progress.consume("Loaded image: " + ref)
        progress.consume("Loaded image: " + ref)
        screen = "\n".join(progress.lines(200))
        self.assertIn("1 of 1", screen)
        self.assertIn("Last imported: Cerebra", screen)
        self.assertNotIn("sha256", screen)
        self.assertNotIn("OCI_IMAGE", screen)

    def test_retry_resets_previous_progress(self):
        ref = "ghcr.io/pib-rocks/cerebra:v0.7.23"
        progress = display["Progress"]([ref])
        progress.consume("Stage: importing local Docker images.")
        progress.consume("Loaded image: " + ref)
        progress.consume("Stage: starting PIB and Cerebra services.")
        progress.consume("Starting offline E2 first boot at 2026-12-21")
        self.assertEqual(progress.stage, 0)
        self.assertEqual(progress.imported, set())
        self.assertIsNone(progress.last_image)

    def test_stages_and_results(self):
        progress = display["Progress"]([])
        progress.consume("Stage: starting PIB and Cerebra services.")
        progress.consume("Container example Started")
        self.assertIn("Step 3 of 5", "\n".join(progress.lines(3)))
        progress.consume("Stage: checking application readiness.")
        self.assertIn("Step 4 of 5", "\n".join(progress.lines(4)))
        progress.consume("Stage: cleaning up startup files.")
        self.assertIn("Step 5 of 5", "\n".join(progress.lines(5)))
        self.assertIn("PIB is ready", "\n".join(progress.lines(5, "ready")))
        self.assertIn("Contact support", "\n".join(progress.lines(5, "failed")))
        self.assertIn("retry automatically", "\n".join(progress.lines(5, "retrying")))


if __name__ == "__main__":
    unittest.main()
