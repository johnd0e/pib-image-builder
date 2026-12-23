# Builder Serialization Check Results

## Live observation

At 2026-12-23 23:10 UTC, strict pinned SSH verified `pib`, ARM64, root `/dev/nvme0n1p2` and PARTUUID `33b0dc54-02`. The stage and data settings matched the documented paths. The stage lock was a regular file owned by `pib:pib` (mode 0644, device 66306, inode 3183616). The build lock was a regular file owned by `root:pib` (mode 0660, device 29, inode 6).

`systemctl list-units --all --type=service` filtered to preparation and build units showed no matching units. `lslocks -o COMMAND,PID,TYPE,MODE,PATH --notruncate` showed no stage or build lock in this sample. No lock was opened or acquired to test this. The result is a snapshot, subject to visibility limits.

`sha256sum /usr/local/sbin/pib-e2-ci-runner-privileged` returned `f97282dc1227a539b3415f7a1fdf46a6f764339bb7d9f43c903b0613c369680`. This is the installed hash; a comparison against the trusted rendered helper was not performed. The source checkout was `15c9da5`.

## Source review

- The workflow sets `PIB_E2_LOCK_WAIT_MAX_SECONDS=600` for preparation and build. `scripts/check-build-host.sh` uses that cap and the Actions deadline minus a publication reserve. It reports a heartbeat and exits 75 on timeout.
- `scripts/prepare-run.sh` takes the stage lock first and a shared build lock second. Its wait uses the configured maximum and job deadline. The build worker takes the stage lock shared and the build lock exclusively in `recipe/pib-build-e2-locked-variants`.
- The privileged build wrapper sets the 600-second limit for the detached worker. A lock-wait exit 75 becomes `RETRYABLE:LOCK_BUSY`. Observer exit does not stop that worker. Preparation and build can reconnect to existing work through their respective status paths.
- The separate 600-second lock in the maintenance wrapper serves a different operation. Review it independently of the normal build queue.

## Pending controlled checks

No artificial lock contention, service stop, cancellation, build dispatch, or fault injection was performed on the live worker. The [verification plan](builder-serialization-checks-plan.md) requires a disposable compatible host and lab runner for a reproduced wait beyond 600 seconds, real deadline and interrupted-wait cases, lock release, failure recovery, duplicate prevention and synchronization ordering. Decide the implementation after those observations and the scheduling assessment. The live snapshot cannot establish behavior under contention.
