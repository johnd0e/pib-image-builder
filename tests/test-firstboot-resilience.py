#!/usr/bin/env python3
"""Exercise first-start recovery using temporary files and no Docker daemon."""
import os
from pathlib import Path
import re
import signal
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (ROOT / "recipe/pib-first-boot").read_text(encoding="utf-8")
UNIT = (ROOT / "recipe/pib-first-boot.service").read_text(encoding="utf-8")


class RecoveryPolicyTest(unittest.TestCase):
    @unittest.skipUnless(os.name == "posix", "requires Linux Bash")
    def test_import_measurements_preserve_load_status(self):
        helpers = "\n".join(re.search(r"^" + name + r"\(\) \{\n.*?^\}", SCRIPT,
                                     re.M | re.S).group()
                            for name in ("metric_now", "metric_elapsed", "metric"))
        load = re.search(r'^  load_start=.*?^  fi$', SCRIPT, re.M | re.S).group()
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "firstboot.log"
            command = (helpers + '\nboot_id=abc-123; metric_attempt=abc123; archive=unused\n'
                       'docker() { return "$TEST_STATUS"; }\n'
                       'record_failure() { :; }\n' + load)
            for status, expected in ((0, "success"), (7, "failed")):
                log.write_text("")
                result = subprocess.run(["bash", "-c", command], capture_output=True,
                                        env=dict(os.environ, metrics_log=str(log), TEST_STATUS=str(status)))
                self.assertEqual(result.returncode, status, result.stderr)
                self.assertIn(f"kind=load boot=abc-123 attempt=abc123 ref=- state={expected}",
                              log.read_text())
                self.assertIn(f"exit={status}", log.read_text())

    def test_service_retries_and_ignores_only_complete_state(self):
        for setting in (
            "ConditionFileNotEmpty=|!/var/lib/pib-image/firstboot-complete",
            "ConditionPathExists=|/opt/pib-image/oci/containers.tar",
            "Restart=on-failure", "RestartSec=60", "RestartPreventExitStatus=78",
            "StartLimitIntervalSec=0", "KillMode=control-group",
        ):
            self.assertIn(setting, UNIT)
        self.assertIn('if [[ -s "$state/firstboot-complete" ]]; then cleanup_startup_archive; exit 0; fi', SCRIPT)
        self.assertIn("exit 78", SCRIPT)
        opener = (ROOT / "recipe/pib-open-hardware-ids").read_text(encoding="utf-8")
        self.assertIn('while [[ ! -s "$state" ]]', opener)

    @unittest.skipUnless(os.name == "posix" and __import__("shutil").which("systemd-analyze"),
                         "requires systemd-analyze")
    def test_systemd_unit_syntax(self):
        with tempfile.TemporaryDirectory() as directory:
            unit = Path(directory) / "pib-first-boot.service"
            unit.write_text(UNIT.replace("/usr/local/sbin/pib-first-boot", "/bin/true"))
            result = subprocess.run(["systemd-analyze", "verify", "--man=no", str(unit)],
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(os.name == "posix" and __import__("shutil").which("systemd-analyze"),
                         "requires systemd-analyze")
    def test_cleanup_condition_retries_only_when_needed(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "complete"
            archive = Path(directory) / "containers.tar"
            command = ["systemd-analyze", "condition",
                       "ConditionFileNotEmpty=|!" + str(marker),
                       "ConditionPathExists=|" + str(archive)]
            def matches():
                return subprocess.run(command, capture_output=True, timeout=15).returncode == 0
            self.assertTrue(matches())
            marker.write_text("ready")
            self.assertFalse(matches())
            archive.touch()
            self.assertTrue(matches())
            archive.unlink()
            self.assertFalse(matches())

    @unittest.skipUnless(os.name == "posix", "requires Bash")
    def test_unexpected_exit_78_remains_retryable(self):
        handler = re.search(r"^on_error\(\) \{\n.*?^\}", SCRIPT, re.M | re.S).group()
        command = handler + '\nrecord_failure() { :; }\n(exit 78); on_error'
        result = subprocess.run(["bash", "-c", command], capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 1)

    def test_recovery_service_waits_for_completed_installation(self):
        import sys
        source = (ROOT / "recipe/pib-install-parity-services").read_text(encoding="utf-8")
        transform = re.search(r"<<\x27PY\x27\n(.*?)\nPY\n", source, re.S).group(1)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            original, generated = root / "original.service", root / "generated.service"
            original.write_text("[Unit]\nAfter=docker.service\n[Service]\nGroup=pib\n"
                                "[Install]\nWantedBy=multi-user.target\n")
            subprocess.run([sys.executable, "-c", transform, str(original), str(generated), "robot"],
                           check=True, timeout=10)
            result = generated.read_text()
            self.assertEqual(result.count("ConditionFileNotEmpty="), 1)
            self.assertIn("ConditionFileNotEmpty=/var/lib/pib-image/firstboot-complete", result)
            self.assertIn("pib-first-boot.service", result)
            self.assertIn("WantedBy=cloud-init.target", result)
            self.assertIn("Group=robot", result)

    def test_archive_survives_until_ready_and_data_is_flushed(self):
        ready = SCRIPT.index("wait_for 'Flask API")
        flush = SCRIPT.index("\nsync\n")
        complete = SCRIPT.index('| write_state_atomically "$state/firstboot-complete"')
        self.assertLess(ready, flush)
        self.assertLess(flush, complete)
        self.assertLess(complete, SCRIPT.index("\ncleanup_startup_archive\n"))
        self.assertIn('[[ -s "$archive" ]] || invalid', SCRIPT)
        self.assertIn("org.pib.e2.firstboot-probe=1", SCRIPT)
        self.assertIn("unrelated container", SCRIPT)


@unittest.skipUnless(os.name == "posix", "requires Linux filesystem and Bash")
class AtomicStateTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        function = re.search(r"^write_state_atomically\(\) \{\n.*?^\}", SCRIPT, re.M | re.S)
        self.assertIsNotNone(function)
        self.helper = self.root / "helper.sh"
        self.helper.write_text(function.group() + "\n", encoding="utf-8")
        self.target = self.root / "firstboot-complete"
        self.command = ["bash", "-c", 'source "$1"; write_state_atomically "$2"',
                        "test", str(self.helper), str(self.target)]

    def test_complete_write_is_readable(self):
        subprocess.run(self.command, input=b"ready\n", check=True, timeout=15)
        self.assertEqual(self.target.read_bytes(), b"ready\n")
        self.assertEqual(self.target.stat().st_mode & 0o777, 0o644)

    def test_interruption_preserves_previous_state(self):
        self.target.write_bytes(b"previous\n")
        process = subprocess.Popen(self.command, stdin=subprocess.PIPE, start_new_session=True)
        try:
            process.stdin.write(b"partial")
            process.stdin.flush()
            deadline = time.monotonic() + 10
            while not list(self.root.glob(".firstboot-complete.*")):
                if process.poll() is not None or time.monotonic() >= deadline:
                    self.fail("atomic writer did not reach its temporary file")
                time.sleep(0.05)
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=5)
            self.assertEqual(self.target.read_bytes(), b"previous\n")
        finally:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=5)
            process.stdin.close()



@unittest.skipUnless(os.name == "posix", "requires Linux and Bash")
class DockerRecoveryTest(unittest.TestCase):
    def setUp(self):
        import json
        import sys
        self.json = json
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.data = self.root / "docker.json"
        self.calls = self.root / "calls"
        self.manifest = self.root / "manifest.tsv"
        self.archive = self.root / "containers.tar"
        self.archive.write_bytes(b"fixture")
        self.manifest.write_text(
            "example/a:v1\tsha256:" + "a" * 64 + "\tsha256:" + "1" * 64 + "\tlinux/arm64\n"
            "example/b:v1\tsha256:" + "b" * 64 + "\tsha256:" + "2" * 64 + "\tlinux/arm64\n"
        )
        self.set_state({"images": {}, "probes": [], "fail_load_once": True})
        docker = self.root / "docker"
        docker.write_text("#!" + sys.executable + "\n" + DOCKER_STUB)
        docker.chmod(0o755)
        self.docker_root = self.root / "docker-root"
        (self.docker_root / "overlay2").mkdir(parents=True)
        self.env = dict(os.environ, PATH=str(self.root) + os.pathsep + os.environ["PATH"],
                        TEST_DATA=str(self.data), TEST_CALLS=str(self.calls),
                        TEST_MANIFEST=str(self.manifest), TEST_ARCHIVE=str(self.archive),
                        TEST_DOCKER_ROOT=str(self.docker_root), TEST_STATE=str(self.root))
        start = SCRIPT.index("# A power loss can interrupt a probe")
        end = SCRIPT.index("export PIB_IMAGE_TAG", start)
        self.command = (
            'set -Eeuo pipefail\n'
            'manifest="$TEST_MANIFEST"; archive="$TEST_ARCHIVE"; state="$TEST_STATE"\n'
            'metrics_log="$TEST_STATE/firstboot.log"; boot_id=abc-123; record_failure() { :; }\n'
            'fail() { echo "$*" >&2; exit 1; }\n'
            'invalid() { echo "$*" >&2; exit 78; }\n'
            + SCRIPT[SCRIPT.index("metric_attempt="):SCRIPT.index('network_evidence=')]
            + SCRIPT[SCRIPT.index("write_state_atomically() {"):SCRIPT.index("record_failure() {")]
            + SCRIPT[start:end]
        )

    def set_state(self, state):
        self.data.write_text(self.json.dumps(state))

    def get_state(self):
        return self.json.loads(self.data.read_text())

    def run_import(self):
        return subprocess.run(["bash", "-c", self.command], env=self.env,
                              capture_output=True, text=True, timeout=30)

    def test_partial_import_resumes_and_cleans_abandoned_probes(self):
        state = self.get_state()
        state["probes"] = ["abandoned-probe"]
        self.set_state(state)
        first = self.run_import()
        self.assertNotEqual(first.returncode, 0)
        self.assertTrue(self.archive.exists())
        self.assertIn("example/a:v1", self.get_state()["images"])
        second = self.run_import()
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(set(self.get_state()["images"]), {"example/a:v1", "example/b:v1"})
        self.assertEqual(self.get_state()["probes"], [])
        self.assertTrue(self.archive.exists())

    def test_measurements_distinguish_partial_and_warm_imports(self):
        first = self.run_import()
        self.assertNotEqual(first.returncode, 0)
        second = self.run_import()
        self.assertEqual(second.returncode, 0, second.stderr)
        third = self.run_import()
        self.assertEqual(third.returncode, 0, third.stderr)
        records = (self.root / "firstboot.log").read_text().splitlines()
        self.assertEqual(sum("kind=load " in line and "state=failed " in line for line in records), 1)
        self.assertEqual(sum("kind=load " in line and "state=success " in line for line in records), 1)
        self.assertEqual(sum("kind=load " in line and "state=skipped " in line for line in records), 1)
        for ref in ("example/a:v1", "example/b:v1"):
            self.assertTrue(any(f"kind=precheck " in line and f"ref={ref} state=usable " in line
                                for line in records))
            self.assertEqual(sum("kind=verify " in line and f"ref={ref} state=success " in line
                                 for line in records), 2)

    def test_temporary_probe_error_does_not_remove_images(self):
        self.set_state({"images": {"example/a:v1": "sha256:" + "1" * 64},
                        "probes": [], "probe_error": "no space left on device"})
        result = self.run_import()
        self.assertNotEqual(result.returncode, 0)
        calls = self.calls.read_text()
        self.assertNotIn("image rm", calls)
        self.assertNotIn("rm -f", calls)
        self.assertNotIn("load --input", calls)

    def test_multiple_tags_require_intervention_without_removal(self):
        ref = "ghcr.io/home-assistant/home-assistant:e2-test"
        alias = "ghcr.io/home-assistant/home-assistant:stable"
        image_id = "sha256:" + "1" * 64
        self.manifest.write_text(ref + "\tsha256:" + "a" * 64 + "\t" + image_id + "\tlinux/arm64\n")
        self.set_state({"images": {ref: image_id, alias: image_id}, "broken": [image_id],
                        "probes": [], "containers": {"managed": {"image": image_id, "project": "pib-backend"}}})
        result = self.run_import()
        self.assertEqual(result.returncode, 78, result.stderr)
        self.assertIn("multiple tags", result.stderr)
        self.assertNotIn("image rm", self.calls.read_text())
        self.assertNotIn("rm -f", self.calls.read_text())
        self.assertEqual(self.get_state()["images"][alias], image_id)
        self.assertTrue(self.archive.exists())

    def test_mismatched_tag_is_replaced_without_removing_old_containers(self):
        old_id = "sha256:" + "9" * 64
        self.set_state({"images": {"example/a:v1": old_id, "other/app:keep": old_id},
                        "containers": {"foreign": {"image": old_id, "project": "other"}},
                        "probes": []})
        result = self.run_import()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("image rm", self.calls.read_text())
        self.assertEqual(self.get_state()["images"]["other/app:keep"], old_id)
        self.assertIn("foreign", self.get_state()["containers"])

    def test_digest_references_require_intervention(self):
        image_id = "sha256:" + "1" * 64
        self.set_state({"images": {"example/a:v1": image_id}, "broken": [image_id],
                        "digests": {image_id: ["example/a@sha256:" + "a" * 64]}, "probes": [],
                        "containers": {"managed": {"image": image_id, "project": "pib-backend"}}})
        result = self.run_import()
        self.assertEqual(result.returncode, 78, result.stderr)
        self.assertNotIn("image rm", self.calls.read_text())
        self.assertNotIn("rm -f", self.calls.read_text())

    def test_shared_id_tags_require_intervention(self):
        image_id = "sha256:" + "1" * 64
        self.manifest.write_text(
            "example/a:v1\tsha256:" + "a" * 64 + "\t" + image_id + "\tlinux/arm64\n"
            "example/b:v1\tsha256:" + "b" * 64 + "\t" + image_id + "\tlinux/arm64\n"
        )
        self.set_state({"images": {"example/a:v1": image_id, "example/b:v1": image_id},
                        "broken": [image_id], "probes": []})
        result = self.run_import()
        self.assertEqual(result.returncode, 78, result.stderr)
        self.assertNotIn("image rm", self.calls.read_text())

    def test_interrupted_removal_resumes_from_journal(self):
        ref = "ghcr.io/home-assistant/home-assistant:e2-test"
        alias = "ghcr.io/home-assistant/home-assistant:stable"
        image_id = "sha256:" + "1" * 64
        self.manifest.write_text(ref + "\tsha256:" + "a" * 64 + "\t" + image_id + "\tlinux/arm64\n")
        self.set_state({"images": {ref: image_id}, "broken": [image_id],
                        "probes": [], "fail_rm_tag": image_id})
        first = self.run_import()
        self.assertNotEqual(first.returncode, 0)
        self.assertTrue((self.root / "firstboot-image-repair").exists())
        self.archive.unlink()
        self.assertEqual(self.run_import().returncode, 78)
        self.archive.write_bytes(b"fixture")
        second = self.run_import()
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertFalse((self.root / "firstboot-image-repair").exists())
        self.assertEqual(self.get_state()["images"][ref], image_id)
        self.assertEqual(self.get_state()["images"][alias], image_id)

    def test_foreign_tag_or_container_is_preserved(self):
        ref = "example/a:v1"
        image_id = "sha256:" + "1" * 64
        for extra in (
            {"images": {ref: image_id, "other/app:keep": image_id}},
            {"images": {ref: image_id},
             "containers": {"foreign": {"image": image_id, "project": "other"}}},
        ):
            with self.subTest(extra=extra):
                self.set_state(dict(extra, broken=[image_id], probes=[]))
                self.calls.unlink(missing_ok=True)
                result = self.run_import()
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("image rm", self.calls.read_text())
                self.assertNotIn("rm -f", self.calls.read_text())

    def test_retag_during_probe_cannot_remove_the_original_image(self):
        image_id = "sha256:" + "1" * 64
        replacement = "sha256:" + "9" * 64
        self.set_state({"images": {"example/a:v1": image_id, "example/b:v1": "sha256:" + "2" * 64},
                        "retag_after_inspect": {"example/a:v1": replacement}, "probes": []})
        result = self.run_import()
        self.assertNotEqual(result.returncode, 0)
        calls = self.calls.read_text()
        self.assertIn("org.pib.e2.firstboot-probe=1 " + image_id, calls)
        self.assertNotIn("image rm", calls)
        self.assertEqual(self.get_state()["images"]["example/a:v1"], replacement)

    def test_persistent_shared_layer_damage_requires_intervention(self):
        image_id = "sha256:" + "1" * 64
        self.set_state({"images": {"example/a:v1": image_id}, "broken": [image_id],
                        "persistent_damage": True, "probes": []})
        result = self.run_import()
        self.assertEqual(result.returncode, 78, result.stderr)
        self.assertIn("shared layer", result.stderr)
        self.assertTrue(self.archive.exists())

    def test_missing_archive_requires_intervention_only_if_needed(self):
        self.archive.unlink()
        self.assertEqual(self.run_import().returncode, 78)
        self.set_state({"images": {"example/a:v1": "sha256:" + "1" * 64,
                                   "example/b:v1": "sha256:" + "2" * 64}, "probes": []})
        result = self.run_import()
        self.assertEqual(result.returncode, 0, result.stderr)



class BrowserConfirmationTest(unittest.TestCase):
    def test_confirmation_requires_matching_page_and_live_endpoint(self):
        import io
        import json
        import sys
        from unittest.mock import patch
        source = (ROOT / "recipe/pib-finalize").read_text(encoding="utf-8")
        check = re.search(r"<<'PY_CONFIRM'\n(.*?)\nPY_CONFIRM", source, re.S).group(1)
        with tempfile.TemporaryDirectory() as directory:
            profile = Path(directory)
            (profile / "DevToolsActivePort").write_text("12345\n/devtools/browser/test\n")
            def response(url, **kwargs):
                if url.endswith("/json/version"):
                    value = {"webSocketDebuggerUrl": "ws://127.0.0.1:12345/devtools/browser/test"}
                else:
                    value = [{"type": "page", "url": "http://127.0.0.1/system/hardware-ids"}]
                return io.BytesIO(json.dumps(value).encode())
            with patch.object(sys, "argv", ["check", directory, "http://127.0.0.1/system/hardware-ids"]), \
                 patch("urllib.request.urlopen", side_effect=response):
                with self.assertRaises(SystemExit) as result:
                    exec(check, {})
                self.assertEqual(result.exception.code, 0)
            # A stale port belonging to a different Chromium session cannot confirm launch.
            (profile / "DevToolsActivePort").write_text("12345\n/devtools/browser/stale\n")
            ticks = iter(range(0, 100, 10))
            with patch.object(sys, "argv", ["check", directory, "http://127.0.0.1/system/hardware-ids"]), \
                 patch("urllib.request.urlopen", side_effect=response), \
                 patch("time.monotonic", side_effect=lambda: next(ticks)), patch("time.sleep"):
                with self.assertRaises(SystemExit) as result:
                    exec(check, {})
                self.assertEqual(result.exception.code, 1)

DOCKER_STUB = r"""
import json, os, sys
from pathlib import Path
path = Path(os.environ["TEST_DATA"])
state = json.loads(path.read_text())
args = sys.argv[1:]
with open(os.environ["TEST_CALLS"], "a") as log:
    log.write(" ".join(args) + "\n")
def save():
    path.write_text(json.dumps(state))
def error(message):
    print(message, file=sys.stderr)
    sys.exit(1)
ids = {}
for row in Path(os.environ["TEST_MANIFEST"]).read_text().splitlines():
    ref, _, image_id, _ = row.split("\t")
    ids[ref] = image_id
images = state.setdefault("images", {})
containers = state.setdefault("containers", {})
if args[0] == "info":
    print(os.environ["TEST_DOCKER_ROOT"])
elif args[0] == "ps":
    if any("firstboot-probe" in arg for arg in args):
        print("\n".join(state.get("probes", [])), end="")
    else:
        ancestor = next((arg.split("=", 1)[1] for arg in args if arg.startswith("ancestor=")), "")
        print("\n".join(name for name, item in containers.items() if item["image"] == ancestor))
elif args[:2] == ["image", "inspect"]:
    ref = args[-1]
    image_id = images.get(ref, ref if ref in images.values() else None)
    if not image_id:
        error("Error response from daemon: No such image: " + ref)
    fmt = args[3] if len(args) > 3 and args[2] == "--format" else ""
    if "RepoDigests" in fmt:
        print("\n".join(state.get("digests", {}).get(image_id, [])))
    elif "RepoTags" in fmt:
        print("\n".join(tag for tag, value in images.items() if value == image_id))
    elif fmt == "{{.Id}}":
        print(image_id)
    elif fmt:
        print(image_id + " linux/arm64")
        replacement = state.get("retag_after_inspect", {}).pop(ref, None)
        if replacement:
            images[ref] = replacement
            save()
elif args[:2] == ["image", "rm"]:
    ref = args[-1]
    if state.get("fail_rm_tag") == ref:
        state["fail_rm_tag"] = None
        save()
        error("interrupted image removal")
    if ref not in images.values():
        error("image ID absent")
    tags = [tag for tag, image_id in images.items() if image_id == ref]
    if len(tags) > 1 and "--force" not in args:
        error("multiple references")
    for tag in tags:
        del images[tag]
    if ref in state.get("broken", []) and not state.get("persistent_damage"):
        state["broken"].remove(ref)
    save()
elif args[:2] == ["image", "tag"]:
    images[args[3]] = images.get(args[2], args[2])
    save()
elif args[0] == "inspect":
    container = containers.get(args[-1])
    if not container:
        error("No such container")
    print(container["image"] if args[2] == "{{.Image}}" else container["project"])
elif args[0] == "create":
    ref = args[-1]
    if state.get("probe_error"):
        error(state["probe_error"])
    image_id = ref if ref in images.values() else images.get(ref)
    if image_id in state.get("broken", []):
        error("Error response from daemon: stat " + os.environ["TEST_DOCKER_ROOT"] +
              "/overlay2/broken: no such file or directory")
    probe = "probe-" + str(state.get("counter", 0))
    state["counter"] = state.get("counter", 0) + 1
    state.setdefault("probes", []).append(probe)
    save()
    print(probe)
elif args[0] == "rm":
    for name in args[1:]:
        if name in state.get("probes", []):
            state["probes"].remove(name)
        containers.pop(name, None)
    save()
elif args[:2] == ["load", "--input"]:
    if state.get("fail_load_once"):
        state["fail_load_once"] = False
        images[next(iter(ids))] = next(iter(ids.values()))
        save()
        error("interrupted import")
    images.update(ids)
    save()
else:
    error("unexpected command " + " ".join(args))
"""

if __name__ == "__main__":
    unittest.main()
