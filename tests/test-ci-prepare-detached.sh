#!/usr/bin/env bash
set -Eeuo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
tmp=$(mktemp -d /tmp/pib-prepare-test.XXXXXX)
trap 'rm -rf -- "$tmp"' EXIT
mkdir -p "$tmp/scripts" "$tmp/recipe" "$tmp/stage/recipe" "$tmp/bin"
cp "$root/recipe/pib-e2-select-variants" "$tmp/recipe/"
cp "$root/recipe/pib-e2-select-variants" "$tmp/stage/recipe/"
sed "s|/home/pib/e2-stage|$tmp/stage|g" "$root/recipe/pib-e2-ci-prepare-worker" >"$tmp/worker"
sed "s|/home/pib/e2-stage|$tmp/stage|g" "$root/scripts/ci-prepare.sh" >"$tmp/scripts/ci-prepare.sh"
cat >"$tmp/bin/id" <<'EOF'
#!/usr/bin/env bash
echo pib
EOF
cat >"$tmp/stage/recipe/pib-e2-prepare-inputs" <<'EOF'
#!/usr/bin/env bash
[[ "$PIB_E2_MIN_FREE_GIB" == 80 ]] || exit 1
echo "E2_INPUT_PREPARATION_PASS run_id=20261215T160403Z-v0.7.21-146773"
EOF
cat >"$tmp/scripts/prepare-run.sh" <<'EOF'
#!/usr/bin/env bash
echo stage >>"$TEST_DIR/stages"
printf "E2_RECIPE_STAGE_SHA256=%064d\n" 0
EOF
cat >"$tmp/bin/systemctl" <<'EOF'
#!/usr/bin/env bash
exit 1
EOF
cat >"$tmp/bin/sudo" <<'EOF'
#!/usr/bin/env bash
mkdir -p "$TEST_DIR/stage/ci-prepare"
echo 'E2_INPUT_PREPARATION_PASS run_id=20261215T160403Z-v0.7.21-146773' >"$TEST_DIR/stage/ci-prepare/123.log"
printf 'run_id=20261215T160403Z-v0.7.21-146773\nversion=v0.7.21\nvariant=pib5edu\n' >"$TEST_DIR/stage/ci-prepare/123.result"
echo 0 >"$TEST_DIR/stage/ci-prepare/123.exit"
EOF
chmod +x "$tmp/bin/"* "$tmp/stage/recipe/pib-e2-prepare-inputs"
export PATH="$tmp/bin:$PATH" TEST_DIR="$tmp" PIB_E2_STAGE_ROOT="$tmp/stage"
mkdir -p "$tmp/stage/ci-prepare"
printf "80\n" >"$tmp/stage/ci-prepare/123.min-free-gib"
bash "$tmp/worker" 123 v0.7.21 pib5edu 2000000000
grep -qx 0 "$tmp/stage/ci-prepare/123.exit"
grep -q E2_INPUT_PREPARATION_PASS "$tmp/stage/ci-prepare/123.log"
rm "$tmp/stage/ci-prepare/123.exit" "$tmp/stage/ci-prepare/123.log"
bash "$tmp/scripts/ci-prepare.sh" 123 v0.7.21 pib5edu | grep -q E2_INPUT_PREPARATION_PASS
bash "$tmp/scripts/ci-prepare.sh" 123 v0.7.21 pib5edu | grep -q E2_INPUT_PREPARATION_PASS
[[ $(wc -l <"$tmp/stages") == 1 ]]
grep -Fq -- '--uid=pib --gid=pib' "$root/recipe/pib-e2-ci-runner-privileged"
grep -Fq 'RuntimeMaxSec=${remaining}s' "$root/recipe/pib-e2-ci-runner-privileged"
sed -n '/^      - name: Select existing run or prepare inputs$/,/^      - name:/p' "$root/.github/workflows/pib-image-builder.yml" | grep -Fq "PIB_E2_MIN_FREE_GIB: \${{ inputs.min_free_gib || '100' }}"
echo 'Detached CI preparation checks passed'
