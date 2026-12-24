#!/usr/bin/env bash
set -euo pipefail

recipe_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../recipe" && pwd)"
wrapper="$recipe_dir/pib-e2-ci-runner-privileged"
sudoers="$recipe_dir/pib-e2-ci-runner.sudoers"
bootstrap="$recipe_dir/pib-e2-bootstrap-runner"
host_bootstrap="$(cd -- "$recipe_dir/../scripts" && pwd)/bootstrap-pib-e2-host-install.sh"
check_runner="$recipe_dir/pib-e2-check-runner"
ci_build="$recipe_dir/pib-e2-ci-build"
prepare_run="$(cd -- "$recipe_dir/../scripts" && pwd)/prepare-run.sh"
fork_worker="$recipe_dir/pib-e2-fork-prepared-run"

[[ -x "$wrapper" ]] || { echo 'Missing executable CI privilege wrapper.' >&2; exit 1; }
[[ -f "$sudoers" ]] || { echo 'Missing CI runner sudoers policy.' >&2; exit 1; }
grep -qx 'pib ALL=(root) NOPASSWD: /usr/local/sbin/pib-e2-ci-runner-privileged \*' "$sudoers"
grep -Fqx 'install -o root -g root -m 0755 "$ci_wrapper_source" "$ci_wrapper_path"' "$bootstrap"
grep -Fqx 'install -o root -g root -m 0755 "$ci_validator_source" "$ci_validator_path"' "$bootstrap"
grep -Fqx 'install -o root -g root -m 0440 "$ci_sudoers_source" "$ci_sudoers_path"' "$bootstrap"
grep -Fq 'tmpfiles_target=' "$bootstrap"
grep -Fq 'systemd-tmpfiles --create "$tmpfiles_target"' "$bootstrap"
grep -Fq "cleanup_helper_target='/usr/local/sbin/pib-e2-cleanup-failed-build-raw'" "$host_bootstrap"
grep -Fqx 'f /run/lock/pib-build-e2-image.lock 0660 root pib -' "$recipe_dir/pib-e2-build-lock.conf"
grep -Fq 'sudo -n "$runner" start "$run_id" "$2"' "$ci_build"
grep -Fq 'sudo -n "$runner" status "$run_id"' "$ci_build"
grep -Fq 'sudo -n "$runner" tail "$run_id"' "$ci_build"
if grep -Eq 'sudo -n tmux|sudo -n tail' "$ci_build"; then
  echo 'CI build helper bypasses the constrained privilege wrapper.' >&2
  exit 1
fi
grep -Fq 'if [[ "$action" == start ]]; then' "$wrapper"
grep -Fq 'Hash all multi-gigabyte inputs once at launch.' "$wrapper"
grep -Fq '[[ -f "$run_dir/recipe/pib-build-e2-locked-variants" && -r "$run_dir/recipe/pib-build-e2-locked-variants" && ! -L "$run_dir/recipe/pib-build-e2-locked-variants" ]]' "$wrapper"
grep -Fq 'install -m 0644 "$source" "$temporary"' "$recipe_dir/pib-e2-finalize-inputs"
grep -Fq 'printf -v worker_command '\''%q '\'' /bin/bash "$worker" "$lock_file" "${selection[@]}"' "$wrapper"
grep -Fq 'worker_script="export PIB_E2_TRUSTED_RECIPE_DIR=$trusted_dir_q; export PIB_E2_BUILD_LOCK_DEADLINE_EPOCH=$worker_deadline PIB_E2_LOCK_WAIT_MAX_SECONDS=600; set +e; $worker_command' "$wrapper"
grep -Fq '/usr/local/libexec/pib-e2-trusted-recipe select' "$wrapper"
grep -Fq 'E2_CI_WORKER_RETRYABLE reason=lock-busy' "$wrapper"
grep -Fq 'E2_CI_BUILD_RETRY_PREVIOUS run_id=%s reason=lock-busy' "$wrapper"
grep -Fq 'RETRYABLE:LOCK_BUSY' "$wrapper"
grep -Fq 'worker_deadline="$(( $(date +%s) + runtime_limit_seconds ))"' "$wrapper"
grep -Fq 'systemd_unit="pib-e2-build-$systemd_run_id.service"' "$wrapper"
grep -Fq 'systemd_run_id="${run_id//./_}"' "$wrapper"
grep -Fq 'systemd-run --quiet --collect --expand-environment=no --unit="$systemd_unit"' "$wrapper"
grep -Fq -- '--property="RuntimeMaxSec=${runtime_limit_seconds}s" --property=TimeoutStopSec=30s' "$wrapper"
grep -Fq 'runtime_limit_seconds=${4:-21600}' "$wrapper"
grep -Fq 'worker_runtime_seconds=${3:-21600}' "$ci_build"
grep -Fq 'systemctl is-active --quiet "$systemd_unit"' "$wrapper"
grep -Fq 'systemctl stop "$systemd_unit"' "$wrapper"
grep -Fq 'E2_CI_WORKER_LOST run_id=%s unit=%s state=%s result=%s' "$wrapper"
grep -Fq 'another launcher is starting this run' "$wrapper"
grep -Fq 'E2_CI_BUILD_ALREADY_ACTIVE run_id=%s unit=%s' "$wrapper"
grep -Fq "flock -n /run/lock/pib-build-e2-image.lock -c true" "$wrapper"
if grep -Eq 'tmux (new-session|attach-session|set-option)' "$wrapper"; then
  echo 'CI runner must use collected systemd units, not persistent tmux sessions.' >&2
  exit 1
fi
grep -Fq 'started_file="$status_dir/$run_id.started"' "$wrapper"
grep -Fq 'retryable_file="$status_dir/$run_id.retryable"' "$wrapper"
grep -Fq 'this run already has a start marker; refusing to restart its worker' "$wrapper"
grep -Fq 'FAIL:125' "$wrapper"
grep -Fq 'cancel)' "$wrapper"
if grep -Fq 'trap cancel_worker_on_exit EXIT' "$ci_build"; then echo 'Observer must not cancel the worker' >&2; exit 1; fi
if grep -Fq '"$runner" cancel "$run_id"' "$ci_build"; then echo 'Observer must not cancel the worker' >&2; exit 1; fi
grep -Fq "build_lock_file='/run/lock/pib-build-e2-image.lock'" "$prepare_run"
grep -Fq 'wait_for_lock 8 -s image-build' "$prepare_run"
grep -Fq 'wait_for_lock -s 9 image-build' "$fork_worker"
grep -Fq 'wait_for_lock -s 9 image-build' "$recipe_dir/pib-e2-prepare-inputs"
grep -Fq 'E2_LOCK_WAIT name=%s' "$prepare_run" "$fork_worker" "$recipe_dir/pib-e2-prepare-inputs"
grep -Fq '[[ "$legacy_run" == "$run_id" ]]' "$wrapper"
grep -Fq '[[ -f /run/lock/pib-build-e2-image.lock && ! -L /run/lock/pib-build-e2-image.lock ]]' "$wrapper"
started_line="$(grep -nF 'mv -- "$started_file.tmp" "$started_file"' "$wrapper" | cut -d: -f1)"
systemd_run_line="$(grep -nF 'systemd-run --quiet --collect --expand-environment=no --unit="$systemd_unit"' "$wrapper" | cut -d: -f1)"
[[ "$started_line" -lt "$systemd_run_line" ]] || {
  echo 'CI runner must persist the run marker before starting its transient systemd unit.' >&2
  exit 1
}
grep -Fq 'echo NOT_STARTED' "$wrapper"
grep -Fq 'E2_CI_BUILD_LOG_PENDING' "$wrapper"
grep -Fq '/usr/bin/tail -n 16 "$logs_dir/matrix.log"' "$wrapper"
grep -Fq 'E2_CI_BUILD_RESUME run_id=%s state=%s' "$ci_build"
grep -Fq 'E2 image build previously failed: $state' "$ci_build"
for check in 'CI privilege wrapper' 'Root build-lock validator' 'CI sudoers policy' 'systemd-run'; do
  grep -Fq "$check" "$check_runner"
done
if grep -Eq 'NOPASSWD:.*(tmux|ALL)' "$sudoers"; then
  echo 'CI sudoers policy grants direct tmux or unrestricted root access.' >&2
  exit 1
fi

expect_usage_failure() {
  local output status
  set +e
  output="$(bash "$wrapper" "$@" 2>&1)"
  status=$?
  set -e
  [[ "$status" == 2 ]] || { printf 'Expected usage exit 2, got %s: %s\n' "$status" "$output" >&2; exit 1; }
  grep -q '^Usage:' <<<"$output" || { printf 'Expected usage text, got: %s\n' "$output" >&2; exit 1; }
}

expect_usage_failure shell /bin/sh
expect_usage_failure start '20261210T100000Z-v0.7.20-1234' shell
expect_usage_failure status '../etc/passwd'
expect_usage_failure check extra

grep -Fq 'start RUN_ID VARIANT_OR_ALL [RUNTIME_SECONDS]' "$wrapper"
grep -Fq 'verify-prepared RUN_ID' "$wrapper"
grep -Fq 'verify-prepared)' "$wrapper"
grep -Fq "cleanup_helper='/usr/local/sbin/pib-e2-cleanup-failed-build-raw'" "$wrapper"
grep -Fq 'cleanup-raw)' "$wrapper"
grep -Fq "readonly checker='/usr/local/sbin/pib-e2-check-runner'" "$wrapper"
grep -Fq 'exec "$checker"' "$wrapper"

if grep -Fq -- '--property=TimeoutStartSec=0' "$wrapper"; then
  echo 'Zero startup timeout immediately terminates transient units on the build host.' >&2
  exit 1
fi
# Execute the actual generated worker command with a disposable stub.
temporary="$(mktemp -d)"
trap 'rm -rf -- "$temporary"' EXIT
sed -n '/^    printf -v worker_command /,/^    worker_script=/p' "$wrapper" >"$temporary/assemble.sh"
[[ -s "$temporary/assemble.sh" ]]
cat >"$temporary/worker" <<'WORKER'
#!/usr/bin/env bash
[[ "$#" == 3 && "$2" == --variant && "$3" == pib5edu ]] || exit 99
exit "$TEST_WORKER_RC"
WORKER
for expected_rc in 0 7 75; do
  (
    export TEST_WORKER_RC="$expected_rc"
    trusted_dir="$temporary"
    worker="$temporary/worker"
    lock_file="$temporary/build-lock.json"
    selection=(--variant pib5edu)
    status_file="$temporary/$expected_rc.exit"
    started_file="$temporary/$expected_rc.started"
    retryable_file="$temporary/$expected_rc.retryable"
    retryable_tmp="$retryable_file.tmp"
    runtime_limit_seconds=21600
    touch "$started_file"
    # shellcheck source=/dev/null
    source "$temporary/assemble.sh"
    if bash -c "$worker_script" >"$temporary/output" 2>&1; then actual_rc=0; else actual_rc=$?; fi
    if [[ "$expected_rc" == 75 ]]; then
      [[ "$actual_rc" == 0 && "$(cat "$retryable_file")" == LOCK_BUSY && ! -e "$started_file" ]]
    else
      [[ "$actual_rc" == "$expected_rc" && "$(cat "$status_file")" == "$expected_rc" ]]
    fi
  )
done

# Exercise the read-only capacity classification against an isolated tree.
fixture="$(mktemp -d)"
trap 'rm -rf -- "$fixture"' EXIT
run_id=20261223T094115Z-v0.7.24-288722
logs_dir="$fixture/logs/$run_id"
mkdir -p "$logs_dir" "$fixture/work/$run_id" "$fixture/candidate/$run_id" "$fixture/bin"
printf '#!/bin/sh\necho 0:644\n' >"$fixture/bin/stat"
chmod +x "$fixture/bin/stat"
sed -n '/^capacity_retryable() {/,/^}/p' "$wrapper" \
  | sed "s|/var/lib/pib-image-build/e2|$fixture|g" >"$fixture/classifier"
source "$fixture/classifier"
export PATH="$fixture/bin:$PATH"
printf 'result=FAIL\nrun_id=%s\nfailed_stage=capacity_check_seed\nexit_code=44\n' "$run_id" >"$logs_dir/matrix.status"
capacity_retryable
touch "$fixture/work/$run_id/partial.raw.img"
if capacity_retryable; then echo 'Capacity retry accepted a partial image.' >&2; exit 1; fi
rm -- "$fixture/work/$run_id/partial.raw.img"
printf 'result=FAIL\nrun_id=%s\nfailed_stage=pimod_build\nexit_code=44\n' "$run_id" >"$logs_dir/matrix.status"
if capacity_retryable; then echo 'Capacity retry accepted a different failure.' >&2; exit 1; fi

echo 'E2 CI privilege wrapper checks passed.'

