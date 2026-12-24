# Builder admission and deadline plan

## Decision

Keep independent preparation and build jobs. Make a contending operation wait, visibly, until the active operation releases the required locks or the real job budget is exhausted. Preserve per-run reconciliation and immutable snapshots. Do not promise FIFO ordering. A persistent queue would need evidence of dropped work or unacceptable waiting and an explicit ordering policy.

The workflow and installed build wrapper currently cap normal waits at 600 seconds. The preparation preflight only probes the build lock. The workflow never exports the preparation job deadline to its staging step, while the detached preparation service has a fixed runtime. Removing a YAML constant alone would leave inconsistent timeouts and an admission race.

## Implementation

1. In .github/workflows/pib-image-builder.yml, start an absolute budget at the beginning of each self-hosted job and explicitly pass it to the relevant steps. Define one reserve convention so check-build-host.sh and the workflow do not both deduct the same reserve. Keep the existing per-run Actions concurrency groups and leave the separate explicit maintenance timeout in place.
2. In scripts/check-build-host.sh and scripts/prepare-run.sh, adopt the same absolute deadline for normal contention. Keep preflight as a diagnostic or cleanup check. Actual admission and recipe selection must happen within the stage-before-build locking section. Keep bounded progress messages and distinguish cancellation, budget expiry and unsafe or missing lock files.
3. In scripts/ci-prepare.sh and recipe/pib-e2-ci-runner-privileged, carry the validated deadline into a new preparation worker and constrain its runtime. Keep same-run status and reattachment available without waiting behind its own locks. Make the worker's admission section the place where stage/recipe selection and preparation are bound together, without handing an unchecked runner path to root.
4. In scripts/build-image.sh, recipe/pib-e2-ci-runner-privileged and recipe/pib-build-e2-locked-variants, derive worker and lock deadlines from the same remaining budget with an administrator-owned upper bound. Reconcile existing work before demanding a launch budget. Account for older frozen recipes, including any that hard-code lock timing, and state which behavior requires a newly prepared or forked run.
5. Update docs/runner-operations.md with job versus worker time, timeout and retry rules, and the marker that identifies a request waiting without mutating state.

## Tests and acceptance

Extend tests/test-self-healing-build-host.sh, tests/test-ci-build-resume.sh, tests/test-ci-prepare-detached.sh and tests/test-prepare-worker-startup.sh. Use controlled clock/wait fixtures for the real deadline, already-expired budget, remaining runtime, stage-before-build order, worker failure, same-run reconciliation and clean recovery after interrupted waiting. Exercise both distinct requests and two observers of one request. A third request should remain eligible once active work releases the locks.

Use a controlled clock to verify that waiting can cross the former 600-second cap, and short-wait fixtures to check continuation after lock release and safe expiry before launch. Assert zero duplicate units, no writes to another run's recipe, and visible wait/recovery markers. Do not spend ten minutes reproducing the current timeout. Then use a separately authorized disposable worker for the backlog-required concurrency, cancellation, failure and recovery checks, all with short waits. There is no need to remeasure idle production locks before implementing.

## Dependencies

Coordinate the admission section with the trusted-recipe plan. Explicit stopping of an active worker is covered by the cancellation plan. Any future workflow-wide queue or tighter short-budget admission policy needs separate operator approval if it changes how accepted jobs wait.

## Deployment and acceptance

**Implementation deployed; acceptance experiment pending.**

Deadline propagation, bounded lock waiting and staged recipe verification were
deployed to the ARM64 worker on 2026-12-24 in commit 7117066. Host preflight,
local lock fixtures and a normal fresh pib5edu build passed. See the
[verification results](builder-serialization-checks-results.md).

### Acceptance experiment

On an authorized disposable worker with real systemd services and isolated
storage, run two distinct requests with a short, controlled hold in the first
operation. Confirm the second reports waiting, does not alter active inputs,
and proceeds after the first releases its locks without a manual retry.
Check stage-before-build lock order and that only one conflicting worker runs.

Repeat with the waiting request cancelled and with the active worker failing
or being explicitly stopped. Confirm the waiting request remains safe, locks
are released after the worker exits, and a fresh request can complete without
duplicate workers or stale state. Distinguish an observer disconnect from an
explicit worker stop. Do not inject faults or publish from the shared builder.

Record request and unit IDs, relevant timestamps, lock/wait markers, exit
states and the final result in the [verification results](builder-serialization-checks-results.md).
Mark acceptance complete only after these cases pass. The former 600-second
limit is covered by the controlled-clock fixture; no ten-minute wait is needed.
FIFO ordering and automatic recipe synchronization are outside this experiment.
