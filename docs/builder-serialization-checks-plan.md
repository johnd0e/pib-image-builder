# Builder Serialization Verification Plan

Use this plan to establish the current behavior and later test a candidate for [serialization and waiting](backlog.md#serialize-builder-operations-and-wait-for-completion). It builds on the [retention, scheduling and cancellation checks](worker-retention-scheduling-cancellation-checks-plan.md). The working runner is available for read-only observation. A separate disposable host is required for all deliberate contention, cancellation and fault injection.

See the [check results](builder-serialization-checks-results.md) for the completed live snapshot and source review. Controlled contention and cancellation checks remain pending.

## 1. Map the installed paths and observe naturally occurring work

Connect using the pinned SSH and identity check in the linked plan. Verify the root PARTUUID before collecting metadata. Record the time and checkout SHA used for source comparison. Commands below assume the documented stage path. If current settings differ, substitute the verified configured path.

```bash
set -eu
date -u -Is
grep -E '"(stage_root|data_root)"' /etc/pib-image-builder/host.json
stat -c '%F %a %U:%G dev=%d inode=%i %n' -- \
  /home/pib/e2-stage/.recipe-stage.lock /run/lock/pib-build-e2-image.lock
systemctl list-units --all --type=service --no-pager --no-legend \
  'pib-e2-prepare-gh-*.service' 'pib-e2-build-*.service'
lslocks -o COMMAND,PID,TYPE,MODE,PATH --notruncate
sha256sum /usr/local/sbin/pib-e2-ci-runner-privileged
```

If a verified matching unit is already active, take one passive sample with `systemctl show "$unit" -p ActiveState -p SubState -p MainPID -p RuntimeMaxUSec -p ExecMainStartTimestamp -p Result`. For a known run ID, read the corresponding single existing log only through a bounded `journalctl -u "$unit" --no-pager -n 100` or `tail -n 100 -- "$existing_log"` where permitted. Extract lock-wait, reconciliation and terminal markers. Distinguish the per-run start lock from the recipe-stage and image-build locks. Treat masked or unreadable lock paths as unavailable; opening a lock file to test it could interfere with a real operation. Do not copy executable helpers to the worker or invoke preflight, staging, privileged status commands that probe locks, synchronization, build or runner lifecycle commands there.

Compare the installed helper's hash against existing trusted rendering or recorded installation evidence first. A locally unrendered repository file may legitimately have a different hash. Confirm the lock-wait phases by reading the checked-out `scripts/check-build-host.sh`, `scripts/prepare-run.sh`, `scripts/ci-prepare.sh`, `recipe/pib-e2-ci-runner-privileged`, `recipe/pib-build-e2-locked-variants`, `recipe/pib-e2-prepare-inputs`, `recipe/pib-e2-fork-prepared-run` and `.github/workflows/pib-image-builder.yml`. Record where budgets start, where stages take and release locks, and which observer can reconnect to a detached operation. Distinguish normal build contention from publication, checks and deliberately bounded maintenance operations. Stop the live check after this snapshot.

## 2. Establish the baseline with isolated tests

Use a distinct, expendable compatible Linux/ARM64 guest with no production stage, data, cache, labels, credentials or publisher. Record guest identity, configured lab roots, and repository revision. Validate every lab path with `findmnt -T "$path"` before running. Start with the existing local fixtures at the checkout root.

```bash
set -euo pipefail
bash tests/test-e2-self-healing-build-host.sh
bash tests/test-e2-ci-build-resume.sh
bash tests/test-e2-ci-prepare-detached.sh
bash tests/test-e2-ci-privilege-wrapper.sh
bash tests/test-e2-prepare-worker-startup.sh
python3 tests/test-portable-builder.py
```

Use the equivalent filenames if the test naming change has already landed. Record existing assertions for stage-before-build lock order, preparation reconciliation, worker retryability and a missing exit marker. The preflight currently emits `HOST_PREFLIGHT_LOCK_BUSY_TIMEOUT` at its configured timeout. The detached build wrapper may expose `RETRYABLE:LOCK_BUSY`. An abandoned build unit with a matching start marker and no terminal record can report `FAIL:125`. Capture actual results rather than assuming every timeout is classified the same way.

## 3. Force controlled long waits and failure cases in the guest

Use the lab version of the normal entry points. For a build worker test, use a fixture prepared run plus a small instrumented payload in the disposable installation so the worker takes its real locks and writes real markers without touching storage outside the lab. For workflow limits and queued cancellation, use the separate lab repository and runner from the linked plan. Use two shell sessions in the disposable guest. Commands below assume the standard builder lock names; use validated lab-configured equivalents when rendering changes paths.

**Build-lock contention baseline**

In session A, hold the build lock for 660 seconds. Verify the lock already exists and is not a symlink. Use the same user and lock file system as the guest build. This command deliberately blocks contenders and is for the verified disposable guest only.

```bash
build_lock=/run/lock/pib-build-e2-image.lock
test -f "$build_lock" && test ! -L "$build_lock"
flock -x "$build_lock" sh -c 'printf "LAB_BUILD_LOCK_ACQUIRED %s\n" "$(date -u -Is)"; sleep 660'
```

After the acquisition marker, in session B run from the lab checkout:

```bash
lab_log=$(mktemp -d "$PIB_TEST_SCRATCH/serialize.XXXXXX")
date -u -Is
env PIB_E2_LOCK_WAIT_MAX_SECONDS=600 PIB_E2_JOB_DEADLINE_EPOCH="$(( $(date +%s) + 1200 ))" \
  bash scripts/check-build-host.sh 2>&1 | tee "$lab_log/preflight.log"
printf 'preflight_rc=%s\n' "${PIPESTATUS[0]}"
```

Run the capture without `errexit` for the expected baseline failure and keep Bash's script status from `PIPESTATUS[0]`. Capture stage recipe inode, mtime and digest of a small known file before, during, and after the wait. Baseline expects a visible heartbeat followed by the configured timeout before the holder releases. Verify no preflight cleanup arguments were supplied. For a future candidate, repeat with the workflow's actual candidate budget configuration and the same 660-second holder. Expect the request to be pending beyond 600 seconds, proceed without retry after release, and still respect a shorter genuine job deadline in a separate case.

**Stage lock and real operation ordering**

Use `flock -x "$lab_stage_root/.recipe-stage.lock" sh -c 'printf "LAB_STAGE_LOCK_ACQUIRED\n"; sleep 660'` in session A after verifying its path. Run `bash scripts/prepare-run.sh stage` in session B using the test revision's normal interface and capture the logs. Expect the recipe to stay byte-identical while waiting and at most one atomic stage replacement after release. Repeat with a fixture preparation worker and with the fixture build path `bash scripts/build-image.sh "$lab_run_id" "$lab_variant" 900` on a separately frozen sandbox run. Compare two contending requests with the same prepared run and with distinct runs. Snapshot a test file in each immutable run during the test, then compare hashes. Compare observed lock acquisition order, worker start count, and any stage writes against the logs. Use `systemctl show "$unit" -p ActiveState -p MainPID -p Result -p RuntimeMaxUSec` and `lslocks -o COMMAND,PID,TYPE,MODE,PATH --notruncate` only for observation in these cases. Record whether publication or observer completion keeps a lock after build phases end.

**Short deadline, cancellation, and recovery**

- Repeat the busy-lock preflight using a real deadline shorter than the holder, with 90 seconds of effective wait for a candidate implementation (for example 390 seconds before a separately subtracted 300-second publication reserve). Verify a bounded failure before mutation. Cancel only the waiting fixture process in a separate case with `kill -TERM "$lab_waiter_pid"` after verifying the PID is the waiting request in this guest. Check timely exit, useful status, no launch marker, and holder still active.
- Use the lab Actions cancellation method from the linked plan while the waiting process belongs to a verified lab job. Test cancellation before work begins and observer loss after a fixture worker starts. Read systemd and markers to determine whether the worker still owns a lock. A same-run observer rerun should reattach or read the existing terminal result where allowed; never start an equivalent second worker during an active one.
- Inject a failure using the lab payload's nonzero exit and, separately, stop only a lab fixture unit before its terminal marker is written. Observe release of both locks and terminal or retryable status. After the fixture ends, verify new work can acquire stage then build lock, previous immutable data bytes are identical, and the recovery path starts no duplicate. Use a short outer case budget; if locks remain, stop tracing without exercising more requests and preserve the evidence.
- Test synchronization placement only after the serialization boundary is verified and a fixed upstream strategy is approved. In the lab use a change marker or fixture hook to compare `prior operation ended → sync returned → freshness checked → preparation started`. Include sync failure and assert new preparation never starts. The actual upstream fetch/install is a separate backlog item and has no live acceptance command here.

**Stop conditions** — Stop if the guest identity or mount differs, a tested workflow retains production access, an unexpected unit or lock holder appears, a lab request can publish or start a physical image write, or the prescribed deadline is exceeded. Preserve exact IDs, status, timestamps and stage/hash evidence. Use the lab's own teardown route only after verifying ownership.

**Decision gate** — Require a reproduced baseline, phase-by-phase budget map and lab observations before choosing a lock/deadline implementation. Decide whether operation lifetime spans jobs only after reviewing the scheduling assessment. Require a real wait longer than 600 seconds, interrupted-wait and deadline cases, safe active-input isolation and successful recovery without duplicates before marking the later change ready. Live observation alone cannot close those gates.
