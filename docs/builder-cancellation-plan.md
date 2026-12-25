# Builder cancellation and recovery plan

## Decision for operator approval

Preserve detached execution on observer disconnect so reruns can reconnect. Make an intentional cancellation a separate, guarded operation that can stop either phase. Treat GitHub's cancelled conclusion as an observer outcome until worker shutdown is verified. Provide one supported procedure that cancels the Actions request first and stops the matching worker when the operator intends to abandon its work. A queued request requires only the Actions cancellation.

An alternative is automatic worker shutdown for every GitHub cancellation, including cancellation from the web UI. The current observer has no reliable distinction between transport loss and an explicit cancel. If GitHub-only cancellation is required, use a separately authenticated source of cancellation intent and evaluate its outages and authorization before implementation. Turning every observer exit into a stop would remove the existing resume behavior.

## Implementation

1. Add guarded preparation cancellation and status to recipe/pib-build-control and its privileged implementation. Match the numeric GitHub run ID to a trusted start record and exact unit. Apply equivalent phase, identity and lifecycle checks to build cancellation. A GitHub run ID and an immutable builder run ID have different lifetimes. Before stopping a build, confirm the active operation belongs to the intended request, including the case where another observer reuses the same immutable run.
2. Serialize start, status and cancellation updates with the existing per-run admission/marker logic. Atomically record cancellation once shutdown is confirmed. Reconcile cancellation racing with success and stopped units missing their terminal marker. Preserve completed results, do not stop an unrelated unit, and document whether a cancelled identity can be reused or requires a new request.
3. Coordinate scripts/prepare-build-job.sh and scripts/build-image.sh with the new terminal status. Keep signal handling in observers limited to exit and clear guidance. Expose both identities and phase in workflow progress so an operator can perform a guarded stop from the prescribed host path. Document the order, verification and retry in docs/runner-operations.md and the runner skill.

## Tests and acceptance

Extend tests/test-ci-privilege-wrapper.sh, tests/test-ci-prepare-detached.sh and tests/test-ci-build-resume.sh. Cover mismatched or reused IDs, repeated stop, success racing with stop, observer loss and reattach, missing marker, and a new request after release. Test a wanted retained completion after observer loss as well as an intentionally stopped worker.

On a separately approved disposable Actions runner and systemd host, cover a queued cancellation and running cancellations in both phases. Verify job outcome and exact unit outcome independently, including process exit, both lock releases, consistent marker and no publication after abandonment. Exercise one CLI and one UI cancellation to validate the documented procedure. Do not use the live worker for destructive acceptance.

## Scheduling and cancellation lab



Require a lab repository plus a distinct labelled ARM64 runner on the expendable guest, independent of production runner registration, storage, network publication and release. A reviewed lab workflow should preserve the existing prepare/build job structure and observer/worker paths while using bounded synthetic workers in lab artifacts and never producing images or releases. Give test cases unique IDs. Retain the same immutable and Actions run identifiers on retry when testing reattachment.

- Submit fixture A, wait until the preparation phase is active, then submit B and C via the lab workflow. Capture job creation, start and completion times with gh api "repos/$lab_repo/actions/runs/$id/attempts/$attempt/jobs" --paginate. Read created_at, started_at and completed_at; collect worker intervals from systemd timestamps. Repeat the same arrival order for the per-job and proposed full-workflow scheduling designs once both exist in the lab. Capture queued items that are replaced or lost, work overlap, completion order, max waiting time and per-run wait. Use worker-local `systemctl show "$unit" -p MemoryCurrent -p MemoryPeak -p CPUUsageNSec` and the job's operation counters as measurements. Synthetic cases establish queue and lock behavior. They do not measure real image build throughput.
- Use `gh run view "$id" -R "$lab_repo" --json status,conclusion,jobs,url` to confirm that the selected lab run is queued and has no corresponding unit. Cancel one queued lab case via GitHub UI and one via `gh run cancel "$id" -R "$lab_repo"`; verify conclusion `cancelled` and no unit, markers or locks for that run. Repeat on separate running cases in both phases. If testing the API separately, use `gh api -X POST "repos/$lab_repo/actions/runs/$id/cancel"` with a fresh lab run.
- For running cases, sample `systemctl show "$unit" -p ActiveState -p SubState -p MainPID -p Result -p RuntimeMaxUSec`, `journalctl -u "$unit" --no-pager -n 100`, and lab marker/storage metadata before cancellation, after GitHub reaches terminal state and after worker exit. A detached worker can outlive its observer. If it persists, record the result before attempting guarded cancellation of only that lab worker. For a build use the installed helper's `cancel "$run_id"` after verifying that run ID and start marker. For a preparation use a lab administrator's `systemctl stop "$unit"` for only the verified lab unit. Once stopped, probe actual lab lock ownership and classify the state from the exit/start markers. Run the same-attempt recovery path only when the status permits it. Use a new run for terminal worker failure as described in the runner guide.
- Abort if any lab job targets a production label or resource, any unrelated work is seen, a worker ID is ambiguous, or a detached job exceeds the agreed case budget. Preserve lab records before cleanup.

Decision gate — Report live observations, controlled outcomes and unavailable evidence separately. Decide about scheduling only after comparing both queue models. Record observer versus worker cancellation and recovery separately for each phase. Production rollout and a detailed implementation plan follow review of these findings.
