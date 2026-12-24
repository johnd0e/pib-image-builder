#!/usr/bin/env bash
set -Eeuo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
mkdir "$tmp/bin"
cat >"$tmp/bin/python3" <<'EOF'
#!/usr/bin/env bash
echo HOST_SETTINGS_REACHED >&2
exit 99
EOF
cat >"$tmp/bin/findmnt" <<'EOF'
#!/usr/bin/env bash
echo /dev/not-nvme
EOF
chmod +x "$tmp/bin/"*
export PATH="$tmp/bin:$PATH"

reject() {
  local expected="$1" output
  shift
  if output="$(bash "$@" 2>&1)"; then
    echo "Unexpected acceptance: $*" >&2
    exit 1
  fi
  [[ "$output" == *"$expected"* ]] || { echo "Unexpected failure: $output" >&2; exit 1; }
  [[ "$output" != *HOST_SETTINGS_REACHED* ]] || { echo 'Host settings accessed before validation.' >&2; exit 1; }
}
for version in v1.2.3-rc1 v1.2.3.dev v1.2.3-extra; do
  reject 'supply an explicit release version' "$root/scripts/prepare-run.sh" prepare --version "$version"
  reject 'version must be an explicit release tag' "$root/recipe/pib-resolve-version" --version "$version"
  run="20261211T120000Z-$version-123"
  for operation in resume fork build; do
    reject 'malformed RUN_ID' "$root/scripts/prepare-run.sh" "$operation" "$run"
  done
done
# A stable version passes validation and reaches the guarded host check.
if output="$(bash "$root/recipe/pib-resolve-version" --version v1.2.3 2>&1)"; then
  echo 'Expected the stubbed host check to fail.' >&2
  exit 1
fi
[[ "$output" == *'run as the pib operator'* || "$output" == *'expected a partition on the internal NVMe'* ]]
# Valid arguments reach the host check without accessing the host.
if output="$(bash "$root/scripts/prepare-run.sh" prepare --version v1.2.3 2>&1)"; then
  echo 'Expected stubbed host check to fail.' >&2
  exit 1
fi
[[ "$output" == *HOST_SETTINGS_REACHED* ]]
for operation in resume fork build; do
  if output="$(bash "$root/scripts/prepare-run.sh" "$operation" 20261211T120000Z-v1.2.3-123 2>&1)"; then
    exit 1
  fi
  [[ "$output" == *HOST_SETTINGS_REACHED* ]]
done
echo 'PIB_IMAGE_VERSION_INPUTS=PASS'
