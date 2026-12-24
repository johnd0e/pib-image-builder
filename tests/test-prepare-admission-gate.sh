#!/usr/bin/env bash
set -Eeuo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
fixture="$(mktemp -d)"
trap 'rm -rf -- "$fixture"' EXIT
mkdir -p "$fixture/stage/recipe"
cp "$root/recipe/pib-lock-budget" "$fixture/stage/recipe/"
touch "$fixture/stage/.recipe-stage.lock"
cat >"$fixture/stage/recipe/pib-prepare-worker" <<'WORKER'
#!/usr/bin/env bash
[[ "$#" == 4 && "$1" == 123 && "$2" == v1.2.3 && "$3" == pib5edu ]]
if flock -n -x "$FIXTURE_STAGE_LOCK" -c true; then
  echo 'Stage lock was not held during startup' >&2
  exit 1
fi
printf 'started\n' >"$FIXTURE_MARKER"
WORKER
awk '/^  gate=/ { capture=1 } /^  systemd-run/ && capture { exit } capture { print }' \
  "$root/recipe/pib-build-control" >"$fixture/gate.sh"
source "$fixture/gate.sh"
source "$fixture/stage/recipe/pib-lock-budget"
digest="$(pib_image_recipe_digest "$fixture/stage/recipe")"
deadline=$(( $(date +%s) + 60 ))
export FIXTURE_MARKER="$fixture/started"
export FIXTURE_STAGE_LOCK="$fixture/stage/.recipe-stage.lock"
bash -c "$gate" -- "$fixture/stage" 123 v1.2.3 pib5edu "$deadline" "$digest"
[[ -s "$FIXTURE_MARKER" ]]
rm -- "$FIXTURE_MARKER"
if bash -c "$gate" -- "$fixture/stage" 123 v1.2.3 pib5edu "$deadline" "$(printf '%064d' 0)" >"$fixture/output" 2>&1; then
  echo 'Changed recipe was accepted' >&2
  exit 1
fi
grep -q PIB_IMAGE_RECIPE_STAGE_CHANGED "$fixture/output"
[[ ! -e "$FIXTURE_MARKER" ]]
rc=0
bash -c "$gate" -- "$fixture/stage" 123 v1.2.3 pib5edu "$(( $(date +%s) - 1 ))" "$digest" >"$fixture/output" 2>&1 || rc=$?
[[ "$rc" == 75 && ! -e "$FIXTURE_MARKER" ]]
grep -q PIB_IMAGE_LOCK_WAIT_EXPIRED "$fixture/output"
echo 'PIB_IMAGE_PREPARE_ADMISSION_GATE=PASS'
