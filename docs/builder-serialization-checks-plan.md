# Builder Serialization Verification Plan

The implementation is deployed. Only the [disposable-worker acceptance experiment](builder-admission-plan.md#acceptance-experiment) remains open. Earlier baseline instructions below describe the pre-implementation state.

Use this plan to establish the current behavior and later test a candidate for [serialization and waiting](backlog.md#serialize-builder-operations-and-wait-for-completion). It builds on the [retention, scheduling and cancellation checks](worker-retention-scheduling-cancellation-checks-plan.md). Source review and existing local fixtures establish the current timeout behavior. Do not reproduce the ten-minute timeout on the working runner. The backlog still requires concurrency, cancellation, failure and recovery checks on a disposable worker; these do not require a ten-minute lock hold.

See the [check results](builder-serialization-checks-results.md) for the completed live snapshot, source review and local fixture results. The proposed change still needs checks after implementation. Use local fixtures for deadline behavior and a disposable worker for the concurrency, cancellation, failure and recovery cases required by the backlog.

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

## 2. Establish the baseline from code and existing fixtures

Review the configured timeout and deadline flow in the source files listed above. Run the existing local fixtures at the checkout root and record the checkout revision. The results document records a successful fixture run at `ff0ccf9`.

```bash
set -euo pipefail
bash tests/test-e2-self-healing-build-host.sh
bash tests/test-e2-ci-build-resume.sh
bash tests/test-e2-ci-prepare-detached.sh
bash tests/test-e2-ci-privilege-wrapper.sh
bash tests/test-e2-prepare-worker-startup.sh
```

These fixtures use source assertions and command stubs. They establish the configured timeout markers, stage-before-build order, preparation reconciliation, retryable worker state and missing-exit handling. They do not prove elapsed-time behavior, and no elapsed-time run is needed to confirm a timeout plainly defined in source. The preflight emits `HOST_PREFLIGHT_LOCK_BUSY_TIMEOUT`; the detached build wrapper may expose `RETRYABLE:LOCK_BUSY`; an unreconciled started unit can report `FAIL:125`.

## 3. Check a future implementation with controlled fixtures

Extend the local fixtures with a controllable clock or short test wait. Do not hold a builder lock for 660 seconds or require a real wait longer than 600 seconds. Simulate crossing the former 600-second limit with the controlled clock. Check:

- A waiting request proceeds once the holder releases the lock, including simulated time beyond the former 600-second cap, provided its job budget remains valid.
- An expired job budget stops the request before it stages or launches work.
- Preparation and build take locks in the documented order; concurrent requests do not start duplicate workers or mutate another run's immutable input.
- A same-run retry reconciles or reattaches to existing work.
- The workflow deadline reaches each worker and bounds its runtime; a publication reserve is deducted once.

Then use the separately authorized disposable worker to check two real contending requests, cancellation, worker failure, lock release, recovery and duplicate prevention with short test waits. Do not run artificial contention or fault injection on the shared working runner.

**Stop conditions** — Stop if the guest identity or mount differs, a tested workflow retains production access, an unexpected unit or lock holder appears, a lab request can publish or start a physical image write, or the prescribed deadline is exceeded. Preserve exact IDs, status, timestamps and stage/hash evidence. Use the lab's own teardown route only after verifying ownership.

**Decision gate** — The current source review and existing fixture results are the baseline; reproducing the current ten-minute timeout is not a prerequisite. The admission plan already selects the direction: wait visibly within one absolute job budget, preserve per-run reconciliation and avoid promising FIFO. After implementation, use controlled fixtures to verify deadline behavior across the former 600-second limit, then complete the backlog-required concurrency and recovery cases on a disposable worker with short waits. Decide whether operation lifetime spans jobs only through the separate scheduling assessment.
