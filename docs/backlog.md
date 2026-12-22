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

## Evaluate reusable Docker recovery

Assess whether exclusive Docker recovery is worth implementing. For a failed
initial installation, reflashing the installation image and starting again
may be simpler and cheaper. Compare that option with recovery in update,
repair and other workflows that could reuse the same mechanism.

First boot currently stops automatic repair for multiple tags or digest
references. Home Assistant and Matter can have both pinned and stable tags,
so an interrupted first boot may require operator intervention.

If the assessment favors a shared recovery mechanism, design a journaled
maintenance phase that can establish exclusive access to the Docker daemon,
including socket activation and other endpoints. Verify ownership of tags,
digests and containers before removing anything. Remove only PIB-owned
references, remove the image with `--no-prune`, import the pinned archive and
probe the root filesystem again. Stop for foreign references or when
exclusive access cannot be established.

Acceptance criteria for the assessment

- Compare recovery cost and risk with reflashing during initial installation.
- Identify other workflows that would benefit from a shared mechanism.
- Record a decision and, if justified, plan tests for stable tags, shared IDs,
  interrupted repair and foreign references on a disposable overlay2 daemon.

## Evaluate shared setup scripts for the installer and image builder

Assess which setup steps can be shared between the pinned PIB installer and
the image builder. The builder already sources selected upstream helpers for
ROS and system settings. Identify further reusable steps and compare the
maintenance cost with the current adapters and release capability discovery.

A shared step should support the running Pi and the offline image filesystem
through explicit inputs or execution modes. Keep network acquisition, live
service operations and image-specific disk handling at their appropriate
boundaries. Avoid invoking the full interactive installer during image builds.

Acceptance criteria for the assessment

- Map candidate steps and their dependencies in both workflows.
- Identify required changes to upstream helpers and their compatibility needs.
- Compare shared steps with the current recipe in terms of parity, testing and
  maintenance cost, including offline first boot.
- Record a decision and a small pilot step if sharing is justified.

## Parameterize image publication and the manifest download URL

Storing and serving finished images on the main build worker is a temporary
publication method. Make the publication mechanism configurable and retain
the worker-hosted HTTP service as an example implementation.

For production use, allow an external publisher script to upload the
verified image to the chosen server or storage service and return its final
download URL. Generate the Imager manifest with that URL only after
publication succeeds. Keep upload credentials outside the repository and
build logs.

Acceptance criteria

- The publisher interface defines its inputs, URL output and failure behavior.
- The example publisher preserves the current worker-hosted workflow.
- A production publisher can be selected without changing image construction
  or manifest generation code.
- Failed uploads or invalid URLs prevent manifest publication.
- Tests cover the publisher contract and the URL recorded in the manifest.


## Assess long-running operation, cache retention and build cancellation

Evaluate unattended operation as the shared download cache and run storage
grow. The cache already supports age, size and free-space policies and skips
locked entries. Check whether configured cleanup is sufficient on the actual
filesystems, including hard-linked inputs, partial downloads and retained
runs. Provide a standard, auditable way to preview and remove old unused
cache entries while preserving active and referenced data.

Review preparation, variant builds and publication concurrency. Separate
Actions runs can interleave preparation and build jobs on the same runner.
A later run's preparation can occupy the runner while an earlier run's
build waits. The host build lock serializes heavy work, while Actions
schedules the jobs separately.

Evaluate how this interleaving affects queue time, total time to a usable
image, fairness, cache reuse, disk space and memory pressure. Compare
per-job scheduling with serializing each complete workflow on the host.
Keep queued work visible and avoid cancelling useful work.

Verify cancellation of queued and running workflows through GitHub Actions
and the CLI/API. Check how cancellation reaches detached systemd workers,
whether locks are released, and what remains on disk. Exercise cancellation
on a disposable runner and document recovery and retry behavior.

Acceptance criteria

- Record retention limits, free-space behavior, preview/apply commands and
  safeguards for active or referenced data.
- Record the concurrency decision and tests for simultaneous requests,
  including interleaved preparation and build jobs and their queue delays.
- Verify queued and running cancellation, worker shutdown, lock release and
  safe retry using a disposable environment.

## Evaluate a simpler documentation structure

Map the maintained documentation files and their links and dependencies.
Identify each document's audience, purpose and source of truth. Look for
overlapping instructions, redundant navigation and paths that require
readers to visit several documents to complete a task.

Assess whether some procedural documents would be more useful as agent skills.
Identify candidates and keep human-facing guidance and shared reference material accessible.

Assess which documents can be merged, shortened or removed while keeping
essential instructions and technical explanations easy to find. Prefer a
short entry point and clear ownership of each topic.

Acceptance criteria

- Produce a dependency map showing entry points and links between documents.
- Identify duplication, contradictions and documents with no useful inbound
  links or distinct purpose.
- Propose a smaller structure and explain the trade-offs, including how to
  preserve useful content and update links.
- Assess which procedures belong in skills and which guidance should remain in
  documentation, including how to avoid duplication.
- Record the recommended changes for review before restructuring.
