# Builder admission and deadline plan

## Decision

Keep independent preparation and build jobs. Make a contending operation wait, visibly, until the active operation releases the required locks or the real job budget is exhausted. Preserve per-run reconciliation and immutable snapshots. Do not promise FIFO ordering. A persistent queue would need evidence of dropped work or unacceptable waiting and an explicit ordering policy.

The deployed implementation propagates an absolute job budget through preparation and build. Admission selects the recipe under stage-before-build locks. Same-run observers can reconnect without launching another worker. Normal contention waits until release or budget expiry.

## Implementation

The workflow supplies the deadline to the preparation and build wrappers. The privileged helper validates the budget and limits worker runtime. Preflight remains diagnostic; admission and immutable recipe selection happen under the locks. See [runner operations](runner-operations.md) for status and retry behavior.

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
[baseline results](#established-baseline).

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
states and the final result in the [acceptance results](#acceptance-results).
Mark acceptance complete only after these cases pass. The former 600-second
limit is covered by the controlled-clock fixture; no ten-minute wait is needed.
FIFO ordering and automatic recipe synchronization are outside this experiment.

## Established baseline

Controlled-clock fixtures cover waiting beyond the former 600-second cap. ARM64 synthetic smoke passed seven shell fixtures and 28 Python tests. The normal ARM64 build in Actions run 51591396660 passed through LAN publication. These results do not cover real contention, cancellation, failure, lock release or retry under systemd; the acceptance experiment above remains open.

## Acceptance results

Real systemd contention, cancellation and recovery checks remain open.
