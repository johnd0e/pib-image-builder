#!/usr/bin/env python3
"""Exercise both frozen recipe naming schemes without modifying host helpers."""
import ast
import contextlib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
validator = (ROOT / "recipe/pib-e2-validate-build-lock").read_text()
section = validator[validator.index("required_recipe = {"):validator.index(
    'if maintenance is not None:\n    frozen_validator_sha')]
legacy = ast.literal_eval(re.search(r"legacy_names = (\{.*?\})", section, re.S).group(1))
finalizer = (ROOT / "recipe/pib-finalize-inputs").read_text()
files = set(re.findall(r"^  ([A-Za-z0-9][A-Za-z0-9._-]*)$", re.search(
    r"^files=\(\n(.*?)^\)", finalizer, re.M | re.S).group(1), re.M))
spec = importlib.util.spec_from_file_location("trusted", ROOT / "scripts/install-trusted-recipe.py")
trusted = importlib.util.module_from_spec(spec)
spec.loader.exec_module(trusted)


class FrozenRecipeTests(unittest.TestCase):
    def make_recipe(self, root, names):
        entries = []
        (root / "recipe").mkdir(exist_ok=True)
        for name in sorted(names):
            data = name.encode()
            (root / "recipe" / name).write_bytes(data)
            entries.append({"path": "recipe/" + name, "size_bytes": len(data),
                            "sha256": hashlib.sha256(data).hexdigest()})
        return {"files": entries}

    def check(self, root, manifest):
        exec(section, {"Path": Path, "hashlib": hashlib, "root": root.resolve(),
                       "run_dir": root, "recipe_manifest": manifest})

    def test_complete_old_and_new_sets(self):
        for names in (files, {legacy.get(n, n) for n in files}):
            with self.subTest(worker=sorted(n for n in names if n.startswith("pib-build-"))):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    manifest = self.make_recipe(root, names)
                    self.check(root, manifest)
                    item = manifest["files"][0]
                    (root / item["path"]).write_bytes(b"tampered")
                    with self.assertRaises(SystemExit):
                        self.check(root, manifest)

    def test_reject_mixed_missing_duplicate_and_unsafe(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = self.make_recipe(root, files)
            entries = manifest["files"]
            mixed = [dict(x) for x in entries]
            item = next(x for x in mixed if x["path"] == "recipe/pib-resolve-version")
            item["path"] = "recipe/pib-e2-resolve-version"
            cases = [mixed, entries[1:], entries + [entries[0]],
                     [dict(entries[0], path="recipe/../escape")] + entries[1:]]
            for case in cases:
                with self.subTest(case=case[0]["path"]), self.assertRaises(SystemExit):
                    self.check(root, {"files": case})

    def test_selector_uses_matching_snapshot_for_each_scheme(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snapshots = root / "snapshots"
            snapshots.mkdir()
            manifests = []
            for index, names in enumerate((files, {legacy.get(n, n) for n in files}), 1):
                run = root / str(index)
                run.mkdir()
                manifest = self.make_recipe(run, names)
                snapshot = snapshots / (str(index) * 64)
                snapshot.mkdir()
                for item in manifest["files"]:
                    name = Path(item["path"]).name
                    (snapshot / name).write_bytes((run / item["path"]).read_bytes())
                manifest_path = run / "manifest.json"
                manifest_path.write_text(json.dumps(manifest))
                manifests.append((manifest_path, snapshot))
            with patch.object(trusted, "ROOT", snapshots), \
                 patch.object(trusted, "require_root_directory"), \
                 patch.object(trusted, "require_root_file"):
                for manifest_path, snapshot in manifests:
                    output = io.StringIO()
                    with contextlib.redirect_stdout(output):
                        trusted.select(manifest_path)
                    self.assertEqual(output.getvalue().strip(), str(snapshot))
                manifest_path, snapshot = manifests[0]
                (snapshot / "pib-build-locked-variants").write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError, "no matching"):
                    trusted.select(manifest_path)
                data = json.loads(manifest_path.read_text())
                data["files"].append({"path": "recipe/pib-build-e2-locked-variants", "sha256": "0"*64})
                manifest_path.write_text(json.dumps(data))
                with self.assertRaisesRegex(ValueError, "exactly one"):
                    trusted.select(manifest_path)


if __name__ == "__main__":
    unittest.main()
