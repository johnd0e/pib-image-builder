#!/usr/bin/env bash
set -Eeuo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
tmp=$(mktemp -d /tmp/pib-prepare-test.XXXXXX)
trap 'rm -rf -- "$tmp"' EXIT
mkdir -p "$tmp/scripts" "$tmp/recipe" "$tmp/stage/recipe" "$tmp/bin"
cp "$root/recipe/pib-select-variants" "$tmp/recipe/"
cp "$root/recipe/pib-select-variants" "$tmp/stage/recipe/"
sed "s|/home/pib/pib-image-stage|$tmp/stage|g" "$root/recipe/pib-prepare-worker" >"$tmp/worker"
sed "s|/home/pib/pib-image-stage|$tmp/stage|g" "$root/scripts/prepare-build-job.sh" >"$tmp/scripts/prepare-build-job.sh"
cat >"$tmp/bin/id" <<'EOF'
#!/usr/bin/env bash
echo pib
EOF
cat >"$tmp/stage/recipe/pib-prepare-inputs" <<'EOF'
#!/usr/bin/env bash
[[ "$PIB_IMAGE_MIN_FREE_GIB" == 80 ]] || exit 1
echo "PIB_IMAGE_INPUT_PREPARATION_PASS run_id=20261215T160403Z-v0.7.21-146773"
EOF
cat >"$tmp/scripts/prepare-run.sh" <<'EOF'
#!/usr/bin/env bash
echo stage >>"$TEST_DIR/stages"
printf "PIB_IMAGE_RECIPE_STAGE_SHA256=%064d\n" 0
EOF
cat >"$tmp/bin/systemctl" <<'EOF'
#!/usr/bin/env bash
exit 1
EOF
cat >"$tmp/bin/sudo" <<'EOF'
#!/usr/bin/env bash
mkdir -p "$TEST_DIR/stage/ci-prepare"
echo 'PIB_IMAGE_INPUT_PREPARATION_PASS run_id=20261215T160403Z-v0.7.21-146773' >"$TEST_DIR/stage/ci-prepare/123.log"
printf 'run_id=20261215T160403Z-v0.7.21-146773\nversion=v0.7.21\nvariant=pib5edu\n' >"$TEST_DIR/stage/ci-prepare/123.result"
echo 0 >"$TEST_DIR/stage/ci-prepare/123.exit"
EOF
chmod +x "$tmp/bin/"* "$tmp/stage/recipe/pib-prepare-inputs"
export PATH="$tmp/bin:$PATH" TEST_DIR="$tmp" PIB_IMAGE_STAGE_ROOT="$tmp/stage"
mkdir -p "$tmp/stage/ci-prepare"
printf "80\n" >"$tmp/stage/ci-prepare/123.min-free-gib"
bash "$tmp/worker" 123 v0.7.21 pib5edu 2000000000
grep -qx 0 "$tmp/stage/ci-prepare/123.exit"
grep -q PIB_IMAGE_INPUT_PREPARATION_PASS "$tmp/stage/ci-prepare/123.log"
rm "$tmp/stage/ci-prepare/123.exit" "$tmp/stage/ci-prepare/123.log"
bash "$tmp/scripts/prepare-build-job.sh" 123 v0.7.21 pib5edu | grep -q PIB_IMAGE_INPUT_PREPARATION_PASS
bash "$tmp/scripts/prepare-build-job.sh" 123 v0.7.21 pib5edu | grep -q PIB_IMAGE_INPUT_PREPARATION_PASS
[[ $(wc -l <"$tmp/stages") == 1 ]]
grep -Fq -- '--uid="$host_user" --gid="$host_group"' "$root/recipe/pib-build-control"
grep -Fq 'RuntimeMaxSec=${remaining}s' "$root/recipe/pib-build-control"
sed -n '/^      - name: Select existing run or prepare inputs$/,/^      - name:/p' "$root/.github/workflows/pib-image-builder.yml" | grep -Fq "PIB_IMAGE_MIN_FREE_GIB: \${{ inputs.min_free_gib || '100' }}"
echo 'Detached CI preparation checks passed'
