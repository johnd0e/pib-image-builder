# Disposable host acceptance

Run this procedure only on an authorized, disposable ARM64 Debian/Raspberry
Pi OS trixie host. The bootstrap changes system packages, services, sudoers
and Docker membership. Builds need substantial disk space and network access.
Use a fresh dedicated cache on this host. Never clear a shared production cache.

## Provision

Select an existing non-root account with no dependency on a host user named
`pib`. Follow [portable host setup](portable-builder.md) to identify the root
PARTUUID and supply an image-account public-key file. Bootstrap with a dedicated
`--cache-root` and record the selected account, paths, devices and command
output. Log in again if Docker group membership changed. Set the image password
through the documented interactive helper.

From the trusted checkout as the build account, run

```bash
python3 scripts/host-settings.py show
python3 scripts/host-settings.py check-storage
bash scripts/check-build-host.sh
bash scripts/inspect-build-host.sh
```

Record the output and verify the host check passes. The host bootstrap must also
pass its sudoers and systemd validation. Confirm the image's `/home/pib`
identity remains unchanged in the rendered recipe.

## Cold and warm builds

Choose an existing stable release with matching backend and Cerebra tags.
The following commands create two independent prepared runs and build the same
variant for each. Keep the logs in a durable acceptance directory. Run in Bash
as the configured build account.

```bash
set -euo pipefail
: "${VERSION:?set VERSION to an existing vX.Y.Z release}"
stage="$(python3 scripts/host-settings.py get stage_root)"
evidence="$HOME/.local/state/pib-image-builder/acceptance-$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$evidence"
bash scripts/pib-cache.sh inspect | tee "$evidence/cache-before.log"
# The dedicated cache must be empty before the cold run.
for temperature in cold warm; do
  bash scripts/prepare-run.sh prepare --ci --version "$VERSION" --variant pib5edu \
    2>&1 | tee "$evidence/$temperature-prepare.log"
  run="$(sed -n 's/^PIB_IMAGE_INPUT_PREPARATION_PASS run_id=//p' "$evidence/$temperature-prepare.log" | tail -n 1)"
  [[ "$run" =~ ^[0-9]{8}T[0-9]{6}Z-v[0-9A-Za-z.-]+-[0-9]+$ ]]
  printf '%s\n' "$run" >"$evidence/$temperature-run-id"
  bash "$stage/recipe/pib-validate-build-lock" "$stage/runs/$run/build-lock.json" \
    2>&1 | tee "$evidence/$temperature-validation.log"
  bash scripts/build-image.sh "$run" pib5edu 21600 \
    2>&1 | tee "$evidence/$temperature-build.log"
done
bash scripts/pib-cache.sh inspect | tee "$evidence/cache-after.log"
```

Inspect the preparation logs for cache hits, misses and transferred bytes.
Verify both build statuses and candidate checksums with the documented host
inspection and publication tools. Record elapsed time and transferred bytes for
both runs. Docker's daemon cache and live package repositories also affect
elapsed time. Image bytes can differ because package resolution is live.

Compare the pinned input identities and asset file hashes.

```bash
python3 - "$stage" "$evidence" <<'PY'
import json
from pathlib import Path
import sys

stage, evidence = map(Path, sys.argv[1:])
def identity(temperature):
    run = (evidence / f"{temperature}-run-id").read_text().strip()
    directory = stage / "runs" / run
    lock = json.loads((directory / "build-lock.json").read_text())
    assets = json.loads((directory / lock["assets"]["manifest_path"]).read_text())
    return {
        "version": lock["software_version"],
        "variants": lock["variants"],
        "smart_chats": lock["smart_chats"],
        "sources": {name: value["commit"] for name, value in lock["sources"].items()},
        "base_image": (lock["base_os"]["image_sha256"], lock["base_os"]["image_size_bytes"]),
        "oci_manifest": lock["containers"]["manifest_sha256"],
        "assets": sorted((f["path"], f["size_bytes"], f["sha256"]) for f in assets["files"]),
        "recipe": lock["recipe"]["files_manifest_sha256"],
    }
cold, warm = identity("cold"), identity("warm")
differences = [key for key in cold if cold[key] != warm[key]]
if differences:
    raise SystemExit("Input identities differ: " + ", ".join(differences))
print("COLD_WARM_INPUT_IDENTITIES=PASS")
PY
```

## Offline fork after eviction

After both jobs have ended and no other workers use the dedicated cache, preview
the clear operation. Apply it only after confirming the cache belongs solely
to this disposable test host. Preserve both run directories and candidates.

```bash
bash scripts/pib-cache.sh clear
# On the disposable test host only, after reviewing the preview
bash scripts/pib-cache.sh clear --apply
cold="$(cat "$evidence/cold-run-id")"
bash scripts/prepare-run.sh fork --ci "$cold" 2>&1 | tee "$evidence/fork.log"
```

Extract the new run ID from the `PIB_IMAGE_PREPARED_RUN_FORK_PASS` line and validate
its lock with the staged validator. Compare its input hashes with the original
lock and confirm the original run remains unchanged. The fork should perform
no asset downloads. Record the results and any failures in the validation
report. Physical boot testing requires separate operator authorization.
