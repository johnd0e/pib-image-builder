#!/usr/bin/env bash
set -euo pipefail

recipe_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../recipe" && pwd)"
wrapper="$recipe_dir/pib-e2-ci-runner-privileged"
sudoers="$recipe_dir/pib-e2-ci-runner.sudoers"
bootstrap="$recipe_dir/pib-e2-bootstrap-runner"
check_runner="$recipe_dir/pib-e2-check-runner"
ci_build="$recipe_dir/pib-e2-ci-build"

[[ -x "$wrapper" ]] || { echo 'Missing executable CI privilege wrapper.' >&2; exit 1; }
[[ -f "$sudoers" ]] || { echo 'Missing CI runner sudoers policy.' >&2; exit 1; }
grep -qx 'pib ALL=(root) NOPASSWD: /usr/local/sbin/pib-e2-ci-runner-privileged \*' "$sudoers"
grep -Fqx 'install -o root -g root -m 0755 "$ci_wrapper_source" "$ci_wrapper_path"' "$bootstrap"
grep -Fqx 'install -o root -g root -m 0755 "$ci_validator_source" "$ci_validator_path"' "$bootstrap"
grep -Fqx 'install -o root -g root -m 0440 "$ci_sudoers_source" "$ci_sudoers_path"' "$bootstrap"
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
grep -Fq 'worker_script="set +e; $worker_command' "$wrapper"
grep -Fq 'tmux new-session -d -s "$session" /bin/bash --noprofile --norc -c "$worker_script"' "$wrapper"
grep -Fq 'tmux set-option -t "=$session" @pib_e2_run_id "$run_id"' "$wrapper"
grep -Fq 'tmux show-options -qv -t "=$session" @pib_e2_run_id' "$wrapper"
grep -Fq 'tmux kill-session -t "=$session" 2>/dev/null || true' "$wrapper"
if grep -Fq 'tmux send-keys' "$wrapper"; then
  echo 'CI runner must start its worker directly and must not race a send-keys command against an interactive shell.' >&2
  exit 1
fi
grep -Fq 'started_file="$status_dir/$run_id.started"' "$wrapper"
grep -Fq 'build session disappeared without recording its exit status; refusing to start a duplicate' "$wrapper"
started_line="$(grep -nF 'mv -- "$started_file.tmp" "$started_file"' "$wrapper" | cut -d: -f1)"
new_session_line="$(grep -nF 'tmux new-session -d -s "$session"' "$wrapper" | cut -d: -f1)"
session_option_line="$(grep -nF 'tmux set-option -t "=$session" @pib_e2_run_id "$run_id"' "$wrapper" | cut -d: -f1)"
[[ "$started_line" -lt "$new_session_line" && "$new_session_line" -lt "$session_option_line" ]] || {
  echo 'CI runner must persist the run marker, create the persistent worker session, then attach its identity.' >&2
  exit 1
}
grep -Fq 'echo NOT_STARTED' "$wrapper"
grep -Fq 'E2_CI_BUILD_LOG_PENDING' "$wrapper"
grep -Fq '/usr/bin/tail -n 16 "$logs_dir/matrix.log"' "$wrapper"
grep -Fq 'E2_CI_BUILD_RESUME run_id=%s state=%s' "$ci_build"
grep -Fq 'E2 image build previously failed: $state' "$ci_build"
for check in 'CI privilege wrapper' 'Root build-lock validator' 'CI sudoers policy'; do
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

grep -Fq 'check | start RUN_ID' "$wrapper"
grep -Fq "readonly checker='/usr/local/sbin/pib-e2-check-runner'" "$wrapper"
grep -Fq 'exec "$checker"' "$wrapper"

echo 'E2 CI privilege wrapper checks passed.'

