#!/usr/bin/env bash
set -euo pipefail

repo_root="$PWD"
[[ -f "$repo_root/recipe/pib-build-client" ]] || {
  echo 'Run this check from the repository root.' >&2
  exit 2
}
build_helper="$repo_root/recipe/pib-build-client"
temporary="$(mktemp -d)"
trap 'rm -rf -- "$temporary"' EXIT

run_id='20261211T080000Z-v0.7.19-10907'
variant='pib5edu'
export PIB_IMAGE_RUNS_ROOT="$temporary/runs"
export PIB_IMAGE_LOGS_ROOT="$temporary/logs"
export PIB_IMAGE_ROOT_PARTUUID_FILE="$temporary/root-partuuid"
export PIB_IMAGE_TEST_STATE="$temporary/runner-state"
export PIB_IMAGE_TEST_STARTS="$temporary/start-count"
export PIB_IMAGE_TEST_CANCELS="$temporary/cancel-count"
export PIB_IMAGE_TEST_POLLS="$temporary/poll-count"
export PIB_IMAGE_TEST_MODE=''
mkdir -p "$PIB_IMAGE_RUNS_ROOT/$run_id" "$PIB_IMAGE_LOGS_ROOT/$run_id" "$temporary/bin"
printf '%s\n' '33b0dc54-02' >"$PIB_IMAGE_ROOT_PARTUUID_FILE"
printf '{"run_id":"%s","state":"prepared","variants":["%s"]}\n' "$run_id" "$variant" >"$PIB_IMAGE_RUNS_ROOT/$run_id/build-lock.json"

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
[[ "$1" == -n && "$2" == /usr/local/sbin/pib-build-control ]] || exit 90
action=$3
case "$action" in
  start)
    printf '%s\n' "$4 $5 ${6:-}" >>"$PIB_IMAGE_TEST_STARTS"
    case "$PIB_IMAGE_TEST_MODE" in
      start-pass) printf PASS >"$PIB_IMAGE_TEST_STATE"; printf 'PIB_IMAGE_BUILD_STARTED run_id=%s selection=%s unit=test.service\n' "$4" "$5" ;;
      start-running) printf RUNNING-THEN-PASS >"$PIB_IMAGE_TEST_STATE"; printf 'PIB_IMAGE_BUILD_STARTED run_id=%s selection=%s unit=test.service\n' "$4" "$5" ;;
      start-already-active) printf RUNNING-THEN-PASS >"$PIB_IMAGE_TEST_STATE"; printf 'PIB_IMAGE_BUILD_ALREADY_ACTIVE run_id=%s unit=test.service\n' "$4" ;;
      retryable-once) printf RUNNING-THEN-PASS >"$PIB_IMAGE_TEST_STATE"; printf 'PIB_IMAGE_BUILD_STARTED run_id=%s selection=%s unit=test.service\n' "$4" "$5" ;;
      start-retryable) printf RETRYABLE:LOCK_BUSY >"$PIB_IMAGE_TEST_STATE"; printf 'PIB_IMAGE_BUILD_STARTED run_id=%s selection=%s unit=test.service\n' "$4" "$5" ;;
      *) exit 91 ;;
    esac
    ;;
  status)
    if [[ "$PIB_IMAGE_TEST_MODE" == attached-running ]]; then echo RUNNING; exit 0; fi
    state="$(cat "$PIB_IMAGE_TEST_STATE")"
    if [[ "$state" == RETRYABLE:LOCK_BUSY ]]; then echo "$state"; exit 0; fi
    case "$state" in
      RUNNING-THEN-PASS)
        count=0
        [[ ! -f "$PIB_IMAGE_TEST_POLLS" ]] || count="$(cat "$PIB_IMAGE_TEST_POLLS")"
        count=$((count + 1))
        printf '%s\n' "$count" >"$PIB_IMAGE_TEST_POLLS"
        if (( count == 1 )); then echo RUNNING; else echo PASS; fi
        ;;
      *) echo "$state" ;;
    esac
    ;;
  tail)
    if [[ "${PIB_IMAGE_TEST_TAIL_FAIL:-0}" == 1 ]]; then exit 97; fi
    echo 'PIB_IMAGE_TEST_TAIL=PASS'
    ;;
  cancel) printf '%s\n' "$4" >>"$PIB_IMAGE_TEST_CANCELS" ;;
  *) exit 92 ;;
esac
SH
chmod +x "$temporary/bin/"*
export PATH="$temporary/bin:$PATH"

write_pass_status() {
  printf 'result=PASS\nrun_id=%s\n' "$run_id" >"$PIB_IMAGE_LOGS_ROOT/$run_id/matrix.status"
  printf 'result=PASS\nrun_id=%s\nvariant=%s\npreflight=PASS\n' "$run_id" "$variant" >"$PIB_IMAGE_LOGS_ROOT/$run_id/build-$variant.status"
}
expect_verified() {
  local output
  output="$(bash "$build_helper" "$run_id" "$variant" 2>&1)" || {
    printf '%s\n' "$output" >&2
    return 1
  }
  grep -Fq "PIB_IMAGE_BUILD_VERIFIED run_id=$run_id variants=$variant" <<<"$output" || {
    printf 'Missing verified result in output:\n%s\n' "$output" >&2
    return 1
  }
}

# A successful detached build must be verified without being started again.
write_pass_status
printf PASS >"$PIB_IMAGE_TEST_STATE"
expect_verified
[[ ! -s "$PIB_IMAGE_TEST_STARTS" ]] || { echo 'A PASS run was started again.' >&2; exit 1; }

# An unfinished detached build is monitored, not duplicated.
write_pass_status
: >"$PIB_IMAGE_TEST_POLLS"
printf RUNNING-THEN-PASS >"$PIB_IMAGE_TEST_STATE"
expect_verified
[[ ! -s "$PIB_IMAGE_TEST_STARTS" ]] || { echo 'A RUNNING run was started again.' >&2; exit 1; }

# A run with no session or exit marker starts exactly once.
write_pass_status
rm -f "$PIB_IMAGE_TEST_STARTS"
printf NOT_STARTED >"$PIB_IMAGE_TEST_STATE"
export PIB_IMAGE_TEST_MODE=start-pass
expect_verified
[[ "$(wc -l <"$PIB_IMAGE_TEST_STARTS" | tr -d ' ')" == 1 ]] || { echo 'A new run was not started exactly once.' >&2; exit 1; }
grep -Fqx "$run_id $variant 21600" "$PIB_IMAGE_TEST_STARTS"

# The Actions workflow can pass its remaining worker budget through to systemd.
rm -f "$PIB_IMAGE_TEST_STARTS"
printf NOT_STARTED >"$PIB_IMAGE_TEST_STATE"
output="$(bash "$build_helper" "$run_id" "$variant" 1200)"
grep -Fq "PIB_IMAGE_BUILD_VERIFIED run_id=$run_id variants=$variant" <<<"$output"
grep -Fqx "$run_id $variant 1200" "$PIB_IMAGE_TEST_STARTS"

# A lock-busy terminal state may retry the same immutable prepared run.
rm -f "$PIB_IMAGE_TEST_STARTS" "$PIB_IMAGE_TEST_POLLS"
printf RETRYABLE:LOCK_BUSY >"$PIB_IMAGE_TEST_STATE"
export PIB_IMAGE_TEST_MODE=retryable-once
output="$(bash "$build_helper" "$run_id" "$variant")"
grep -Fq "PIB_IMAGE_BUILD_VERIFIED run_id=$run_id variants=$variant" <<<"$output"
[[ "$(wc -l <"$PIB_IMAGE_TEST_STARTS" | tr -d ' ')" == 1 ]] || { echo 'A retryable lock-wait run was not restarted exactly once.' >&2; exit 1; }

# A worker that cannot acquire the global lock exits retryably and is not
# cancelled as though it had failed after changing image state.
rm -f "$PIB_IMAGE_TEST_STARTS" "$PIB_IMAGE_TEST_CANCELS"
printf NOT_STARTED >"$PIB_IMAGE_TEST_STATE"
export PIB_IMAGE_TEST_MODE=start-retryable
if bash "$build_helper" "$run_id" "$variant" >"$temporary/retryable-lock.log" 2>&1; then
  echo 'A lock-busy retryable result unexpectedly passed.' >&2
  exit 1
fi
grep -Fq 'PIB_IMAGE_BUILD_RETRYABLE' "$temporary/retryable-lock.log"
[[ ! -s "$PIB_IMAGE_TEST_CANCELS" ]] || { echo 'A retryable no-write worker was incorrectly cancelled.' >&2; exit 1; }

# A capacity refusal before image creation can retry the same prepared run.
rm -f "$PIB_IMAGE_TEST_STARTS" "$PIB_IMAGE_TEST_POLLS"
printf RETRYABLE:CAPACITY >"$PIB_IMAGE_TEST_STATE"
export PIB_IMAGE_TEST_MODE=retryable-once
output="$(bash "$build_helper" "$run_id" "$variant")"
grep -Fq "PIB_IMAGE_BUILD_VERIFIED run_id=$run_id variants=$variant" <<<"$output"
[[ "$(wc -l <"$PIB_IMAGE_TEST_STARTS" | tr -d ' ')" == 1 ]] || { echo 'Capacity retry did not start exactly once.' >&2; exit 1; }

# A completed failure remains visible and is never silently restarted.
printf FAIL:1 >"$PIB_IMAGE_TEST_STATE"
rm -f "$PIB_IMAGE_TEST_STARTS"
if bash "$build_helper" "$run_id" "$variant" >"$temporary/failure.log" 2>&1; then
  echo 'A failed run unexpectedly passed.' >&2
  exit 1
fi
grep -Fq 'E2 image build previously failed: FAIL:1' "$temporary/failure.log"
grep -Fq 'PIB_IMAGE_TEST_TAIL=PASS' "$temporary/failure.log"
[[ ! -s "$PIB_IMAGE_TEST_STARTS" ]] || { echo 'A failed run was automatically restarted.' >&2; exit 1; }

# A failed observer must leave its detached worker running for reconciliation.
write_pass_status
: >"$PIB_IMAGE_TEST_POLLS"
printf NOT_STARTED >"$PIB_IMAGE_TEST_STATE"
export PIB_IMAGE_TEST_MODE=start-running
export PIB_IMAGE_TEST_TAIL_FAIL=1
if bash "$build_helper" "$run_id" "$variant" >"$temporary/owned-cancel.log" 2>&1; then
  echo 'A failing monitor unexpectedly passed.' >&2
  exit 1
fi
[[ ! -s "$PIB_IMAGE_TEST_CANCELS" ]] || { echo 'A failed observer cancelled the detached worker.' >&2; exit 1; }

# A duplicate start that attaches to an existing worker does not own it.
: >"$PIB_IMAGE_TEST_CANCELS"
: >"$PIB_IMAGE_TEST_POLLS"
printf NOT_STARTED >"$PIB_IMAGE_TEST_STATE"
export PIB_IMAGE_TEST_MODE=start-already-active
if bash "$build_helper" "$run_id" "$variant" >"$temporary/already-active-no-cancel.log" 2>&1; then
  echo 'A failing duplicate monitor unexpectedly passed.' >&2
  exit 1
fi
[[ ! -s "$PIB_IMAGE_TEST_CANCELS" ]] || { echo 'A duplicate start cancelled another invocation worker.' >&2; exit 1; }

# A monitor that attaches directly to a running worker must not cancel it.
: >"$PIB_IMAGE_TEST_CANCELS"
export PIB_IMAGE_TEST_MODE=attached-running
if bash "$build_helper" "$run_id" "$variant" >"$temporary/attached-no-cancel.log" 2>&1; then
  echo 'A failing attached monitor unexpectedly passed.' >&2
  exit 1
fi
[[ ! -s "$PIB_IMAGE_TEST_CANCELS" ]] || { echo 'An attached monitor cancelled a worker it did not start.' >&2; exit 1; }
unset PIB_IMAGE_TEST_TAIL_FAIL

echo 'E2 CI build resume checks passed.'

