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
source_run_id='20260101T000000Z-v0.7.19-10001'
"$script" --fork-run-id "$source_run_id" --variant all --publish-manifest >/dev/null
grep -Fqx "fork_run_id=$source_run_id" "$calls"
grep -Fqx 'variant=all' "$calls"
grep -Fqx 'publish_manifest=true' "$calls"

: >"$calls"
cleanup_ids='20260101T000001Z-v0.7.19-10002,20260101T000002Z-v0.7.19-10003'
"$script" --fork-run-id "$source_run_id" --variant pib5edu \
  --cleanup-failed-raw-run-ids "$cleanup_ids" >/dev/null
grep -Fqx "cleanup_failed_raw_run_ids=$cleanup_ids" "$calls"

if "$script" --run-id "$source_run_id" \
  --cleanup-failed-raw-run-ids 20260101T000001Z-v0.7.19-10002 >/dev/null 2>&1; then
  echo 'expected cleanup with a frozen existing run to fail' >&2
  exit 1
fi
if "$script" --fork-run-id "$source_run_id" \
  --cleanup-failed-raw-run-ids '20260101T000001Z-v0.7.19-10002,20260101T000001Z-v0.7.19-10002' >/dev/null 2>&1; then
  echo 'expected duplicate cleanup IDs to fail' >&2
  exit 1
fi

if "$script" --version v0.7.19 --run-id "$source_run_id" >/dev/null 2>&1; then
  echo 'expected mutually exclusive source inputs to fail' >&2
  exit 1
fi
if "$script" --version v0.7.19 --variant not-a-variant >/dev/null 2>&1; then
  echo 'expected unsupported variant to fail' >&2
  exit 1
fi

echo 'workflow dispatch helper checks passed'
