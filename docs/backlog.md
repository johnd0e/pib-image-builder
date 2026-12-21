# Backlog

## Discover release capabilities and generate the build plan

See the [dependency lifecycle policy](dependency-lifecycle-policy.md) for the current decision and its rationale. Replace unconditional component assumptions with a release-aware recipe. The selected upstream revision and hardware variant determine what to acquire, install, and verify.

- **Discovery** — read a machine-readable upstream component contract where available. Until then, isolate upstream-specific detection in a tested adapter. Record the pinned revision and evidence for each decision. Refuse unknown or contradictory states.
- **Build plan** — freeze the resolved component states and dependencies in the run plan and lock. Distinguish required, disabled, and retired components. Introduce support for retired or legacy components only when explicitly required.
- **Execution** — drive acquisition, installation, service enablement, and first-boot checks from that plan. Verify required components and the absence of retired components.

Acceptance criteria

- A release that retires Ollama does not download or install Ollama or its model.
- Unsupported component policies are rejected until an explicit adapter is required.
- Missing or conflicting discovery evidence fails before expensive downloads.
- Tests cover supported and unknown states, including the final image preflight.

## Reuse the first-boot progress display

When another long-running operation needs on-device feedback, reuse the
first-boot display mechanism for updates, recovery or container imports.
Give each operation its own log and readiness/failure status. Keep the
display closed during normal startup and close it after successful completion.

Acceptance criteria

- The selected operation opens the display and reports its actual progress.
- Failures remain visible until acknowledged.
- First-boot behavior continues to work.