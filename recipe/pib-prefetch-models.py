#!/usr/bin/env python3
"""Prefetch the selected backend's pinned voice files into the shared cache."""
import argparse
import importlib
from pathlib import Path
import re
import sys

from pib_download_cache import Cache, SHA, digest, regular


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-root", required=True, type=Path)
    parser.add_argument("--backend", required=True, type=Path)
    parser.add_argument("--destination", required=True, type=Path)
    parser.add_argument("--legacy-whisper-cache", type=Path)
    args = parser.parse_args()
    cache = Cache(args.cache_root)
    scripts = args.backend / "setup/installation_scripts"
    sys.path.insert(0, str(scripts))
    for model in ("whisper", "supertone"):
        module_path = scripts / f"provision_{model}_model.py"
        config_path = args.backend / f"voice/{model}-model.yaml"
        if not module_path.is_file() or not config_path.is_file():
            print(f"MODEL_CACHE_UNSUPPORTED model={model}; using release installer")
            continue
        module = importlib.import_module(f"provision_{model}_model")
        if not all(hasattr(module, name) for name in ("load_config", "pinned_files", "download_url")):
            print(f"MODEL_CACHE_UNSUPPORTED model={model}; using release installer")
            continue
        vendored = args.backend / f"voice/{model}"
        marker = Path("model.bin") if model == "whisper" else Path("onnx/tts.json")
        if (vendored / marker).is_file() or (
            model == "whisper" and vendored.is_dir()
            and any((child / marker).is_file() for child in vendored.iterdir() if child.is_dir())
        ):
            continue
        config = module.load_config(args.backend)
        files = module.pinned_files(config)
        destination = args.destination / model
        if model == "whisper":
            size_name = str(config.get("model_size", "small"))
            if not re.fullmatch(r"[A-Za-z0-9._-]+", size_name) or size_name in (".", ".."):
                raise ValueError("invalid Whisper model size")
            destination /= size_name
        for name, pin in files.items():
            relative = Path(name)
            if relative.is_absolute() or ".." in relative.parts or not relative.parts:
                raise ValueError("unsafe model file path")
            key, size = str(pin["sha256"]), int(pin["size"])
            if not SHA.fullmatch(key) or size < 0:
                raise ValueError("invalid model pin")
            target = destination / relative
            if regular(target) and target.stat().st_size == size and digest(target) == key:
                continue
            if model == "whisper" and args.legacy_whisper_cache:
                legacy = args.legacy_whisper_cache / key
                if regular(legacy) and legacy.stat().st_size == size and digest(legacy) == key:
                    cache.put(key, legacy, size, "legacy-whisper")
            url = module.download_url(config, name)
            cache.fetch(url, key, target, size)


if __name__ == "__main__":
    main()
