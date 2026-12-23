# Builder cancellation and recovery plan

## Decision for operator approval

Preserve detached execution on observer disconnect so reruns can reconnect. Make an intentional cancellation a separate, guarded operation that can stop either phase. Treat GitHub's cancelled conclusion as an observer outcome until worker shutdown is verified. Provide one supported procedure that cancels the Actions request first and stops the matching worker when the operator intends to abandon its work. A queued request requires only the Actions cancellation.

An alternative is automatic worker shutdown for every GitHub cancellation, including cancellation from the web UI. The current observer has no reliable distinction between transport loss and an explicit cancel. If GitHub-only cancellation is required, use a separately authenticated source of cancellation intent and evaluate its outages and authorization before implementation. Turning every observer exit into a stop would remove the existing resume behavior.

## Implementation

1. Add guarded preparation cancellation and status to recipe/pib-e2-ci-runner-privileged. Match the numeric GitHub run ID to a trusted start record and exact unit. Apply equivalent phase, identity and lifecycle checks to build cancellation. A GitHub run ID and an immutable builder run ID have different lifetimes. Before stopping a build, confirm the active operation belongs to the intended request, including the case where another observer reuses the same immutable run.
2. Serialize start, status and cancellation updates with the existing per-run admission/marker logic. Atomically record cancellation once shutdown is confirmed. Reconcile cancellation racing with success and stopped units missing their terminal marker. Preserve completed results, do not stop an unrelated unit, and document whether a cancelled identity can be reused or requires a new request.
3. Coordinate scripts/ci-prepare.sh and scripts/build-image.sh with the new terminal status. Keep signal handling in observers limited to exit and clear guidance. Expose both identities and phase in workflow progress so an operator can perform a guarded stop from the prescribed host path. Document the order, verification and retry in docs/runner-operations.md and the runner skill.

## Tests and acceptance

Extend tests/test-e2-ci-privilege-wrapper.sh, tests/test-e2-ci-prepare-detached.sh and tests/test-e2-ci-build-resume.sh. Cover mismatched or reused IDs, repeated stop, success racing with stop, observer loss and reattach, missing marker, and a new request after release. Test a wanted retained completion after observer loss as well as an intentionally stopped worker.

On a separately approved disposable Actions runner and systemd host, cover a queued cancellation and running cancellations in both phases. Verify job outcome and exact unit outcome independently, including process exit, both lock releases, consistent marker and no publication after abandonment. Exercise one CLI and one UI cancellation to validate the documented procedure. Do not use the live worker for destructive acceptance.
