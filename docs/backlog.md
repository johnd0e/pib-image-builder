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

## Unify setup for the standard installer and image builder

Evaluate the maximum practical unification of steps, structure and scripts
for running the standard PIB installer and building an offline installation
image. Aim for one maintained implementation of each shared configuration
step so that release changes reach both deployment paths without repeated
manual reconciliation.

Map both workflows end to end, including entry points, dependency ordering,
configuration, packages, assets, services, Compose profiles and first boot.
Identify duplicated logic and consolidate common steps into versioned upstream
helpers or a shared setup library. Evaluate a common step structure and explicit
inputs for hardware variants, release capabilities and deployment mode.

Keep live-session operations, offline filesystem configuration, network
acquisition and disk-image handling at explicit boundaries. Preserve offline
first boot and the standard installer's interactive behavior. Avoid running
the full interactive installer in an image chroot.

Plan how shared scripts are distributed and pinned across repositories and
releases. Compare the maintenance cost and compatibility implications with
the current adapters and release capability discovery. Identify changes needed
in the backend installer and image builder, including migration of existing
release support.

Acceptance criteria for the assessment

- Produce a step and dependency map showing shared, adapted and necessarily
  deployment-specific operations.
- Propose a common script layout, interfaces, execution modes and ownership of
  shared configuration, with a plan to remove duplicated implementations.
- Describe a staged migration and validation strategy for both deployment
  paths, including offline first boot and physical acceptance boundaries.
- Record the decision, remaining exceptions and a first pilot step with
  measurable parity and maintenance benefits.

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

## Serialize builder operations and wait for completion

Make new requests wait for the active preparation or build to finish before
starting work that changes the local recipes. Remove the separate 600-second
lock-wait limit for normal contention. Use the actual host locks and worker
state, including detached systemd workers, to decide when the builder is ready.

Run recipe synchronization as the first step of the next request, after the
previous operation has finished and before freshness checks and preparation.
Coordinate staging, synchronization and builds with a consistent lock order.
Keep waiting visible and cancellable. Handle worker failure and abandoned
operations without starting duplicate builds or modifying active inputs.
Account for GitHub Actions job limits and report an interrupted wait clearly.

This is a prerequisite for automatic recipe synchronization and for validating
the privilege-separation migration without disrupting active work. Coordinate
with the existing cache, concurrency and cancellation assessment.

Acceptance criteria

- A request waits for an active operation beyond ten minutes and proceeds
  after it finishes without requiring a manual retry.
- Recipe updates never modify inputs used by an active worker.
- Concurrent requests, cancellation, worker failure and recovery are tested
  on a disposable worker; no duplicate builds or deadlocks occur.

## Separate builder administration from build execution

Evaluate and implement a least-privilege model for unattended builds. Keep
administrative access separate from the build account. Inventory actual sudo,
Docker socket, filesystem and mount access before changing permissions.
A rootful Docker socket grants root-level access, so assess moving required
operations behind controlled services or helpers. Image construction still
needs privileged operations for loop devices and mounts.

Review every privileged entry point for execution of user-writable code and
unsafe inputs. Preserve recovery access and existing build, inspection,
publication and cleanup workflows during migration. Assess network isolation
separately under the isolated-worker security task.

Acceptance criteria

- Document the current privilege paths and the proposed account and service
  boundaries, including how administrators recover access.
- Demonstrate that the build account cannot obtain unrestricted root through
  sudo, Docker or writable privileged scripts.
- Verify builds, cancellation, cleanup and publication on a disposable worker
  with the new permissions before applying the model to the active worker.

## Trusted recipe updates — decision

Keep one current recipe on the builder. After the previous operation finishes,
check the fixed upstream repository's main branch before starting a new build.
Fetch and install the latest recipe when it changes. Use that local copy for
the entire operation. Do not offer per-job recipe versions or require operators
to select a commit. If the freshness check or update fails, stop the new
request with a clear error instead of silently using stale recipes.

Use a root-owned helper with a narrowly scoped NOPASSWD rule. The helper
obtains main from the fixed repository itself and installs the trusted copy
under the existing locks. Do not accept arbitrary recipes, paths or repositories
from the runner. Protect main and workflow changes, and restrict access to
the privileged worker. No separate recipe signing service is planned.

The update depends on serializing builder operations. Preserve active
inputs and handle previously prepared runs whose recipes no longer match.
System helper and host configuration changes remain administrative operations
through the existing SSH path. Separate runner and administrative privileges,
including Docker access, before relying on this security boundary.

Acceptance criteria

- An unchanged main starts without reinstalling the recipe or prompting.
- A changed main is fetched and installed before preparation, after active
  work finishes. Concurrent requests cannot modify active inputs.
- Unavailable upstream, unsafe source and failed updates stop the new request
  with a clear error. Test recovery without duplicate builds.
- Verify branch and workflow protection and document rollback and recovery.

## Assess security requirements for an isolated build worker

Determine how to prevent the build worker from reaching the corporate
network while retaining the connections needed for unattended builds.
Inventory GitHub Actions, source repositories, container registries, package
mirrors, DNS, time synchronization, management and image publication.

Evaluate a dedicated network segment with firewall rules enforced outside
the worker. Deny access to corporate networks by default for IPv4 and IPv6,
and allow only required outbound services. Assess a separate publication
endpoint for Imager downloads and a controlled administrative access path.
The current worker-hosted catalog and image URLs need particular review.

Acceptance criteria

- Document required flows, destinations, ports and their owners.
- Propose network placement, egress rules, management access and publication
  changes, including how credentials and runner privileges are protected.
- Define tests that prove corporate destinations are unreachable while
  preparation, build and publication still work.
- Record operational trade-offs and obtain network/security review before
  applying changes.

## Assess building ARM64 images on an x86 host

Evaluate the feasibility and cost of building the same ARM64 images on an x86
host. Compare full-system emulation with available virtualization approaches.
KVM normally accelerates guests of the host architecture, so evaluate where
ARM64 emulation would still be required.

Acceptance criteria

- Identify the required host tools, privileges, storage and network access.
- Estimate build time, memory use and operational complexity against the native
  ARM64 worker, using a disposable trial if practical.
- Record whether the resulting image can pass the existing validation and
  offline first-boot checks, and recommend whether to pursue this route.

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

## Simplify redundant builder names

Review the use of `e2` in recipe, script, workflow and configuration names.
The repository currently has one primary build workflow, so the prefix or
suffix may add no useful distinction. Also audit other naming suffixes for
values that are constant across all uses.

Remove redundant names where they carry no meaning. Keep names that distinguish
real variants or roles. Check references, installed helper paths and existing
worker compatibility before renaming, and update documentation and tests with
the implementation.
