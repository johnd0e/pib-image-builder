#!/usr/bin/env bash
set -Eeuo pipefail

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
fixture="$(mktemp -d)"
trap 'rm -rf -- "$fixture"' EXIT
fixture="$(cd -- "$fixture" && pwd -P)"
mkdir -p "$fixture/stage/recipe" "$fixture/stage/runs" "$fixture/bin"
cp "$repo_root/recipe/pib-e2-lock-budget" "$fixture/stage/recipe/"
touch "$fixture/stage/.recipe-stage.lock" "$fixture/build.lock"

# Redirect only the copied worker's host paths. No production files or locks are used.
sed -e "s|/home/pib/e2-stage|$fixture/stage|g" \
    -e "s|/run/lock/pib-build-e2-image.lock|$fixture/build.lock|g" \
    "$repo_root/recipe/pib-e2-prepare-inputs" >"$fixture/worker"
for helper in pib-e2-resolve-version pib-e2-acquire-containers pib-e2-acquire-assets \
  pib-e2-acquire-base-os pib-e2-acquire-ollama pib-e2-prepare-payload \
  pib-e2-finalize-inputs pib-e2-validate-build-lock; do
  printf '%s\n' '# fixture' >"$fixture/stage/recipe/$helper"
done
printf '%s\n' '#!/usr/bin/env bash' 'echo FIXTURE_RESOLVER_REACHED' 'exit 42' >"$fixture/stage/recipe/pib-e2-resolve-version"
printf '%s\n' '#!/usr/bin/env bash' 'echo /dev/nvme0n1p2' >"$fixture/bin/findmnt"
printf '%s\n' '#!/usr/bin/env bash' 'exit 0' >"$fixture/bin/tmux"
printf '%s\n' '#!/usr/bin/env bash' 'exit 0' >"$fixture/bin/flock"
chmod +x "$fixture/bin/"*
# The production worker refuses root. The fixture never accesses host paths.
if (( EUID == 0 )); then
  sed -i 's/\[\[ "\$EUID" -ne 0 \]\]/[[ 1 -ne 0 ]]/' "$fixture/worker"
fi
set +e
PATH="$fixture/bin:$PATH" bash "$fixture/worker" --worker --version v0.7.21 --variant pib5edu >"$fixture/output" 2>&1
rc=$?
set -e
if (( rc == 0 )) || ! grep -Fq 'FIXTURE_RESOLVER_REACHED' "$fixture/output" ||
  ! grep -Fq 'version resolution failed with exit code 42' "$fixture/output"; then
  cat "$fixture/output" >&2
  echo 'Preparation worker did not reach the isolated resolver.' >&2
  exit 1
fi
echo 'E2_PREPARE_WORKER_STARTUP=PASS'
