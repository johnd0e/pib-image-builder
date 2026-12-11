#!/usr/bin/env bash
set -euo pipefail

repo_root="$PWD"
[[ -f "$repo_root/recipe/pib-e2-ci-build" ]] || {
  echo 'Run this check from the repository root.' >&2
  exit 2
}
build_helper="$repo_root/recipe/pib-e2-ci-build"
temporary="$(mktemp -d)"
trap 'rm -rf -- "$temporary"' EXIT

run_id='20261211T080000Z-v0.7.19-10907'
variant='pib5edu'
export PIB_E2_RUNS_ROOT="$temporary/runs"
export PIB_E2_LOGS_ROOT="$temporary/logs"
export PIB_E2_ROOT_PARTUUID_FILE="$temporary/root-partuuid"
export PIB_E2_TEST_STATE="$temporary/runner-state"
export PIB_E2_TEST_STARTS="$temporary/start-count"
export PIB_E2_TEST_POLLS="$temporary/poll-count"
export PIB_E2_TEST_MODE=''
mkdir -p "$PIB_E2_RUNS_ROOT/$run_id" "$PIB_E2_LOGS_ROOT/$run_id" "$temporary/bin"
printf '%s\n' '33b0dc54-02' >"$PIB_E2_ROOT_PARTUUID_FILE"
printf '{"run_id":"%s","state":"prepared","variants":["%s"]}\n' "$run_id" "$variant" >"$PIB_E2_RUNS_ROOT/$run_id/build-lock.json"

cat >"$temporary/bin/id" <<'SH'
#!/usr/bin/env bash
if [[ "${1:-}" == -un ]]; then echo pib; else exec /usr/bin/id "$@"; fi
SH
cat >"$temporary/bin/findmnt" <<'SH'
#!/usr/bin/env bash
echo /dev/nvme0n1p2
SH
cat >"$temporary/bin/sleep" <<'SH'
#!/usr/bin/env bash
exit 0
SH
cat >"$temporary/bin/sudo" <<'SH'
#!/usr/bin/env bash
[[ "$1" == -n && "$2" == /usr/local/sbin/pib-e2-ci-runner-privileged ]] || exit 90
action=$3
case "$action" in
  start)
    printf '%s\n' "$4 $5" >>"$PIB_E2_TEST_STARTS"
    case "$PIB_E2_TEST_MODE" in
      start-pass) printf PASS >"$PIB_E2_TEST_STATE" ;;
      start-running) printf RUNNING-THEN-PASS >"$PIB_E2_TEST_STATE" ;;
      *) exit 91 ;;
    esac
    ;;
  status)
    state="$(cat "$PIB_E2_TEST_STATE")"
    case "$state" in
      RUNNING-THEN-PASS)
        count=0
        [[ ! -f "$PIB_E2_TEST_POLLS" ]] || count="$(cat "$PIB_E2_TEST_POLLS")"
        count=$((count + 1))
        printf '%s\n' "$count" >"$PIB_E2_TEST_POLLS"
        if (( count == 1 )); then echo RUNNING; else echo PASS; fi
        ;;
      *) echo "$state" ;;
    esac
    ;;
  tail) echo 'E2_TEST_TAIL=PASS' ;;
  *) exit 92 ;;
esac
SH
chmod +x "$temporary/bin/"*
export PATH="$temporary/bin:$PATH"

write_pass_status() {
  printf 'result=PASS\nrun_id=%s\n' "$run_id" >"$PIB_E2_LOGS_ROOT/$run_id/matrix.status"
  printf 'result=PASS\nrun_id=%s\nvariant=%s\npreflight=PASS\n' "$run_id" "$variant" >"$PIB_E2_LOGS_ROOT/$run_id/build-$variant.status"
}
expect_verified() {
  local output
  output="$(bash "$build_helper" "$run_id" "$variant" 2>&1)" || {
    printf '%s\n' "$output" >&2
    return 1
  }
  grep -Fq "E2_CI_BUILD_VERIFIED run_id=$run_id variants=$variant" <<<"$output" || {
    printf 'Missing verified result in output:\n%s\n' "$output" >&2
    return 1
  }
}

# A successful detached build must be verified without being started again.
write_pass_status
printf PASS >"$PIB_E2_TEST_STATE"
expect_verified
[[ ! -s "$PIB_E2_TEST_STARTS" ]] || { echo 'A PASS run was started again.' >&2; exit 1; }

# An unfinished detached build is monitored, not duplicated.
write_pass_status
: >"$PIB_E2_TEST_POLLS"
printf RUNNING-THEN-PASS >"$PIB_E2_TEST_STATE"
expect_verified
[[ ! -s "$PIB_E2_TEST_STARTS" ]] || { echo 'A RUNNING run was started again.' >&2; exit 1; }

# A run with no session or exit marker starts exactly once.
write_pass_status
rm -f "$PIB_E2_TEST_STARTS"
printf NOT_STARTED >"$PIB_E2_TEST_STATE"
export PIB_E2_TEST_MODE=start-pass
expect_verified
[[ "$(wc -l <"$PIB_E2_TEST_STARTS" | tr -d ' ')" == 1 ]] || { echo 'A new run was not started exactly once.' >&2; exit 1; }

# A completed failure remains visible and is never silently restarted.
printf FAIL:1 >"$PIB_E2_TEST_STATE"
rm -f "$PIB_E2_TEST_STARTS"
if bash "$build_helper" "$run_id" "$variant" >"$temporary/failure.log" 2>&1; then
  echo 'A failed run unexpectedly passed.' >&2
  exit 1
fi
grep -Fq 'E2 image build previously failed: FAIL:1' "$temporary/failure.log"
[[ ! -s "$PIB_E2_TEST_STARTS" ]] || { echo 'A failed run was automatically restarted.' >&2; exit 1; }

echo 'E2 CI build resume checks passed.'

