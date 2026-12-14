#!/usr/bin/env bash
set -Eeuo pipefail

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
script="$repo_root/scripts/dispatch-build.sh"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
mkdir -p "$tmp/bin"
calls="$tmp/calls"
export GH_CALLS_FILE="$calls"

cat >"$tmp/bin/gh" <<'FAKE_GH'
#!/usr/bin/env bash
set -Eeuo pipefail
{
  printf 'CALL\n'
  printf '%s\n' "$@"
} >>"$GH_CALLS_FILE"
case "$1" in
  repo) printf 'johnd0e/pib-image-builder\n' ;;
  *) : ;;
esac
FAKE_GH
chmod +x "$tmp/bin/gh"
export PATH="$tmp/bin:$PATH"

"$script" --help >/dev/null
if "$script" --variant pib5edu >/dev/null 2>&1; then
  echo 'expected dispatch without a source input to fail' >&2
  exit 1
fi
if [[ -e "$calls" ]]; then
  echo 'invalid input reached gh' >&2
  exit 1
fi

"$script" --version v0.7.19 --variant pib5edu >"$tmp/output"
grep -Fq 'WORKFLOW_DISPATCH=ACCEPTED repository=johnd0e/pib-image-builder ref=main' "$tmp/output"
grep -Fqx 'workflow' "$calls"
grep -Fqx '.github/workflows/pib-image-builder.yml' "$calls"
grep -Fqx -- '--repo' "$calls"
grep -Fqx 'johnd0e/pib-image-builder' "$calls"
grep -Fqx -- '--ref' "$calls"
grep -Fqx 'main' "$calls"
grep -Fqx 'variant=pib5edu' "$calls"
grep -Fqx 'publish_manifest=false' "$calls"
grep -Fqx 'version=v0.7.19' "$calls"

: >"$calls"
"$script" --fork-run-id 20261211T223126Z-v0.7.19-80678 --variant all --publish-manifest >/dev/null
grep -Fqx 'fork_run_id=20261211T223126Z-v0.7.19-80678' "$calls"
grep -Fqx 'variant=all' "$calls"
grep -Fqx 'publish_manifest=true' "$calls"

: >"$calls"
cleanup_ids='20261211T171132Z-v0.7.19-53376,20261211T221622Z-v0.7.19-69507,20261211T223126Z-v0.7.19-80678'
"$script" --fork-run-id 20261211T223126Z-v0.7.19-80678 --variant pib5edu \
  --cleanup-failed-raw-run-ids "$cleanup_ids" >/dev/null
grep -Fqx "cleanup_failed_raw_run_ids=$cleanup_ids" "$calls"

if "$script" --run-id 20261211T223126Z-v0.7.19-80678 \
  --cleanup-failed-raw-run-ids 20261211T171132Z-v0.7.19-53376 >/dev/null 2>&1; then
  echo 'expected cleanup with a frozen existing run to fail' >&2
  exit 1
fi
if "$script" --fork-run-id 20261211T223126Z-v0.7.19-80678 \
  --cleanup-failed-raw-run-ids '20261211T171132Z-v0.7.19-53376,20261211T171132Z-v0.7.19-53376' >/dev/null 2>&1; then
  echo 'expected duplicate cleanup IDs to fail' >&2
  exit 1
fi

if "$script" --version v0.7.19 --run-id 20261211T223126Z-v0.7.19-80678 >/dev/null 2>&1; then
  echo 'expected mutually exclusive source inputs to fail' >&2
  exit 1
fi
if "$script" --version v0.7.19 --variant not-a-variant >/dev/null 2>&1; then
  echo 'expected unsupported variant to fail' >&2
  exit 1
fi

echo 'workflow dispatch helper checks passed'
