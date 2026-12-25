#!/usr/bin/env python3
"""Check the current frozen recipe contract."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("trusted", ROOT / "scripts/install-trusted-recipe.py")
trusted = importlib.util.module_from_spec(spec)
spec.loader.exec_module(trusted)


class CurrentNames(unittest.TestCase):
    def test_only_current_worker_is_selectable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snapshot = root / ("a" * 64)
            snapshot.mkdir()
            data = b"worker"
            (snapshot / "pib-build-worker").write_bytes(data)
            manifest = root / "manifest.json"
            def write(names):
                manifest.write_text(json.dumps({"files": [
                    {"path": "recipe/" + name, "sha256": hashlib.sha256(data).hexdigest()}
                    for name in names]}))
            with patch.object(trusted, "ROOT", root), patch.object(trusted, "require_root_directory"), patch.object(trusted, "require_root_file"):
                write(["pib-build-worker"])
                trusted.select(manifest)
                for names in (["pib-build-locked-variants"], ["pib-build-worker", "pib-build-locked-variants"]):
                    write(names)
                    with self.assertRaises(ValueError):
                        trusted.select(manifest)

    def test_frozen_recipe_rejects_missing_extra_and_tampered_files(self):
        import re
        finalizer = (ROOT / "recipe/pib-finalize-inputs").read_text()
        names = set(re.findall(r"^  ([A-Za-z0-9][A-Za-z0-9._-]*)$",
                               re.search(r"^files=\(\n(.*?)^\)", finalizer, re.M | re.S).group(1), re.M))
        validator = (ROOT / "recipe/pib-validate-build-lock").read_text()
        contract = validator[validator.index("required_recipe = {"):validator.index("if maintenance is not None:\n    frozen_validator_sha")]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            recipe = root / "recipe"
            recipe.mkdir()
            entries = []
            for name in sorted(names):
                data = name.encode()
                (recipe / name).write_bytes(data)
                entries.append(dict(path="recipe/" + name, size_bytes=len(data),
                                    sha256=hashlib.sha256(data).hexdigest()))
            def check(files):
                exec(contract, dict(Path=Path, hashlib=hashlib, root=root, run_dir=root,
                                    recipe_manifest={"files": files}))
            check(entries)
            optimization_names = {"pib_hash_image_stream.py", "pib-stream-zstd",
                                  "pib-stream-hash-policy", "pib-cow-variant.py"}
            prior_recipe = [item for item in entries if Path(item["path"]).name not in optimization_names]
            check(prior_recipe)
            for name in sorted(optimization_names):
                with self.subTest(missing_optimization_helper=name), self.assertRaises(SystemExit):
                    check([item for item in entries if Path(item["path"]).name != name])
            for bad in (entries[1:], entries + [entries[0]],
                        entries + [dict(entries[0], path="recipe/pib-e2-retired")],
                        [dict(entries[0], path="recipe/../escape")] + entries[1:]):
                with self.assertRaises(SystemExit):
                    check(bad)
            (recipe / Path(entries[0]["path"]).name).write_bytes(b"tampered")
            with self.assertRaises(SystemExit):
                check(entries)


if __name__ == "__main__":
    unittest.main()
