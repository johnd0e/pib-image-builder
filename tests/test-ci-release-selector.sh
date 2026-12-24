#!/bin/bash
set -euo pipefail

recipe_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../recipe" && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
releases="$tmp/releases"
runs="$tmp/runs"
mkdir -p "$releases" "$runs/20261210T100000Z-v0.7.20-1234" "$runs/20261210T100001Z-v0.7.20-1235"
run_id=20261210T100000Z-v0.7.20-1234
prepared_run_id=20261210T100001Z-v0.7.20-1235
run_dir="$runs/$run_id"
python3 - "$runs" "$run_id" "$prepared_run_id" "$recipe_dir" <<'PY'
import hashlib, json, re, sys
from pathlib import Path
runs, *ids, recipe_dir = map(Path, sys.argv[1:])
finalizer = (recipe_dir / "pib-finalize-inputs").read_text()
names = re.findall(r"^  ([A-Za-z0-9][A-Za-z0-9._-]*)$",
                   re.search(r"^files=\(\n(.*?)^\)", finalizer, re.M | re.S).group(1), re.M)
def digest(data):
    return hashlib.sha256(data).hexdigest()
for run in ids:
    directory = runs / run
    recipe = directory / "recipe"
    recipe.mkdir()
    entries = []
    for name in names:
        data = name.encode()
        (recipe / name).write_bytes(data)
        entries.append(dict(path="recipe/" + name, size_bytes=len(data), sha256=digest(data)))
    def write(name, obj):
        data = json.dumps(obj).encode()
        (directory / name).write_bytes(data)
        return digest(data)
    recipe_hash = write("recipe-manifest.json", dict(files=entries))
    plan_hash = write("build-plan.json", dict(schema_version=1, run_id=str(run),
        software_version="v0.7.20", smart_chats="disabled",
        target_first_boot=dict(package_install_or_upgrade=False, docker_pull_or_build=False,
                               network_required_for_local_readiness=False)))
    data = b"fixture"
    (directory / "fixture.bin").write_bytes(data)
    sha = digest(data)
    def item(path, checksum, size=None):
        value = {path: "fixture.bin", checksum: sha}
        if size: value[size] = len(data)
        return value
    lock = dict(schema_version=1, state="prepared", run_id=str(run), software_version="v0.7.20",
        smart_chats="disabled", release_match="same_tag_in_both_repositories",
        variants=["pib4edu", "pib5edu"],
        sources={name: dict(tag="v0.7.20", commit="a"*40) for name in ("pib-backend", "cerebra")},
        base_os={**item("image_path", "image_sha256", "image_size_bytes"),
                 **item("manifest_path", "manifest_sha256")},
        containers={**item("archive_path", "archive_sha256", "archive_bytes"),
                    **item("manifest_path", "manifest_sha256")},
        assets=item("manifest_path", "manifest_sha256"), ollama=item("manifest_path", "manifest_sha256"),
        payload={**item("archive_path", "archive_sha256", "archive_size_bytes"),
                 **item("manifest_path", "manifest_sha256")},
        build_plan=dict(manifest_path="build-plan.json", manifest_sha256=plan_hash),
        recipe=dict(files_manifest_path="recipe-manifest.json", files_manifest_sha256=recipe_hash))
    lock_hash = write("build-lock.json", lock)
    (directory / "build-lock.json.sha256").write_text(lock_hash + "  build-lock.json\n")
PY
printf '%s\n' "$run_id" >"$releases/v0.7.20.run"
printf '%s\n' "$run_id" >"$releases/v0.7.20.prepared.run"

actual="$(bash "$recipe_dir/pib-resolve-release-run" v0.7.20 "$releases" "$runs")"
[[ "$actual" == "$run_id" ]]
prepared_actual="$(bash "$recipe_dir/pib-resolve-release-prepared-run" v0.7.20 "$releases" "$runs")"
[[ "$prepared_actual" == "$run_id" ]]
printf '%s\n' "$prepared_run_id" >"$releases/v0.7.20.prepared.run"
recovered_actual="$(bash "$recipe_dir/../scripts/resolve-release-recovery.sh" v0.7.20 "$releases" "$runs")"
[[ "$recovered_actual" == "$run_id" ]] || { echo 'Release-ready run must take precedence over a prepared-only marker.' >&2; exit 1; }
rm "$releases/v0.7.20.run"
recovered_actual="$(bash "$recipe_dir/../scripts/resolve-release-recovery.sh" v0.7.20 "$releases" "$runs")"
[[ "$recovered_actual" == "$prepared_run_id" ]] || { echo 'Prepared marker must be selected when release-ready marker is absent.' >&2; exit 1; }
rm "$releases/v0.7.20.prepared.run"
recovered_actual="$(bash "$recipe_dir/../scripts/resolve-release-recovery.sh" v0.7.20 "$releases" "$runs")"
[[ -z "$recovered_actual" ]] || { echo 'Missing release markers must request fresh preparation.' >&2; exit 1; }
printf '%s\n' "$run_id" >"$releases/v0.7.20.run"
printf '%s\n' "$run_id" >"$releases/v0.7.20.prepared.run"

# Automatic release runs must contain both education variants.
python3 - "$run_dir/build-lock.json" <<'PY'
import json, sys
from pathlib import Path
path = Path(sys.argv[1])
lock = json.loads(path.read_text(encoding="utf-8"))
lock["variants"] = ["pib4edu", "pib5edu"]
path.write_text(json.dumps(lock), encoding="utf-8")
PY
(cd "$run_dir" && sha256sum build-lock.json > build-lock.json.sha256)
[[ "$(bash "$recipe_dir/pib-resolve-release-run" v0.7.20 "$releases" "$runs")" == "$run_id" ]]

python3 - "$run_dir/build-lock.json" <<'PY'
import json, sys
from pathlib import Path
path = Path(sys.argv[1])
lock = json.loads(path.read_text(encoding="utf-8"))
lock["variants"] = ["pib5edu"]
path.write_text(json.dumps(lock), encoding="utf-8")
PY
(cd "$run_dir" && sha256sum build-lock.json > build-lock.json.sha256)
if bash "$recipe_dir/pib-resolve-release-run" v0.7.20 "$releases" "$runs" >/dev/null 2>&1; then
  echo 'Release tag without both education variants was accepted.' >&2
  exit 1
fi
if bash "$recipe_dir/pib-resolve-release-prepared-run" v0.7.20 "$releases" "$runs" >/dev/null 2>&1; then
  echo 'Prepared release marker without both education variants was accepted.' >&2
  exit 1
fi

if bash "$recipe_dir/pib-resolve-release-run" v0.7.21 "$releases" "$runs" >/dev/null 2>&1; then
  echo 'Missing release marker was accepted.' >&2
  exit 1
fi
if bash "$recipe_dir/pib-resolve-release-prepared-run" v0.7.21 "$releases" "$runs" >/dev/null 2>&1; then
  echo 'Missing prepared release marker was accepted.' >&2
  exit 1
fi

printf '%s\n' "$run_id" >"$releases/v0.7.21.run"
if bash "$recipe_dir/pib-resolve-release-run" v0.7.21 "$releases" "$runs" >/dev/null 2>&1; then
  echo 'Mismatched marker version was accepted.' >&2
  exit 1
fi
printf '%s\n' "$run_id" >"$releases/v0.7.21.prepared.run"
if bash "$recipe_dir/pib-resolve-release-prepared-run" v0.7.21 "$releases" "$runs" >/dev/null 2>&1; then
  echo 'Mismatched prepared marker version was accepted.' >&2
  exit 1
fi

# Both marker types must reject a retired or mixed frozen recipe even when
# its manifest and lock checksums have been updated consistently.
for marker in v0.7.20.run v0.7.20.prepared.run; do
  printf '%s\n' "$prepared_run_id" >"$releases/$marker"
  fixture="$runs/$prepared_run_id"
  cp "$fixture/recipe-manifest.json" "$tmp/original-manifest"
  cp "$fixture/build-lock.json" "$tmp/original-lock"
  cp "$fixture/build-lock.json.sha256" "$tmp/original-sum"
  python3 - "$fixture" <<'PY'
import hashlib, json, sys
from pathlib import Path
root = Path(sys.argv[1])
manifest = root / "recipe-manifest.json"
data = json.loads(manifest.read_text())
next(item for item in data["files"] if item["path"] == "recipe/pib-build-worker")["path"] = "recipe/pib-build-locked-variants"
raw = json.dumps(data).encode()
manifest.write_bytes(raw)
lock_path = root / "build-lock.json"
lock = json.loads(lock_path.read_text())
lock["recipe"]["files_manifest_sha256"] = hashlib.sha256(raw).hexdigest()
raw = json.dumps(lock).encode()
lock_path.write_bytes(raw)
(root / "build-lock.json.sha256").write_text(hashlib.sha256(raw).hexdigest() + "  build-lock.json\n")
PY
  if bash "$recipe_dir/../scripts/resolve-release-recovery.sh" v0.7.20 "$releases" "$runs" >/dev/null 2>&1; then
    echo "Retired recipe accepted via $marker" >&2; exit 1
  fi
  cp "$tmp/original-manifest" "$fixture/recipe-manifest.json"
  cp "$tmp/original-lock" "$fixture/build-lock.json"
  cp "$tmp/original-sum" "$fixture/build-lock.json.sha256"
  rm "$releases/$marker"
done

echo 'E2 CI release selector checks passed.'
