# Backlog

## Discover release capabilities and generate the build plan

See the [dependency lifecycle policy](dependency-lifecycle-policy.md). The build
lock already records a plan and the current adapter handles retired Ollama.
Extend this to release-aware component discovery and execution.

- **Discovery** — prefer a machine-readable upstream contract. Until available,
  isolate upstream-specific detection in a tested adapter. Record the pinned
  revision and evidence. Reject unknown or contradictory states before expensive
  downloads.
- **Plan and execution** — extend the frozen plan to record component states and
  dependencies. Drive acquisition, installation, service enablement and checks
  from it. Support legacy components only when explicitly required.

Acceptance criteria

- Preserve the existing Ollama retirement behavior.
- Test supported and unknown states, early rejection and final image preflight.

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

Use the existing [workflow map](maintaining-image-recipe.md) and
[parity audit](installer-parity.md) to identify remaining duplicated logic.
Evaluate maximum practical unification of steps, structure and scripts through
versioned upstream helpers or a shared setup library.

Keep live-session operations, offline filesystem configuration, network
acquisition and disk-image handling at explicit boundaries. Preserve offline
first boot and the standard installer's interactive behavior. Avoid running
the full interactive installer in an image chroot.

Plan how shared scripts are distributed and pinned across repositories and
releases. Compare maintenance cost and compatibility with the current adapters
and release capability discovery.

Acceptance criteria for the assessment

- Update the existing map where needed to distinguish shared, adapted and
  deployment-specific operations.
- Propose common script interfaces, execution modes and ownership of configuration.
- Describe staged migration and validation for both paths, including offline
  first boot and physical acceptance boundaries. Record a first pilot with
  measurable benefits.

## Parameterize image publication and the manifest download URL

The manifest already accepts a configurable base URL with a fixed path per run.
Worker-hosted HTTP remains the example publication method. Add a configurable
external publisher that uploads a verified image and returns its final download
URL. Generate the manifest only after publication succeeds. Keep credentials
outside the repository and logs.

Acceptance criteria

- Define publisher inputs, URL output and failure behavior.
- Preserve the current worker-hosted workflow as an example publisher.
- Allow selecting a production publisher without changing image construction
  or manifest generation.
- Failed uploads or invalid URLs prevent manifest publication.
- Test the publisher contract and the URL recorded in the manifest.

## Assess long-running operation, cache retention and build cancellation

Cache age, size and free-space policies, preview/apply and protection for locked
entries already exist. Check whether cleanup is sufficient on the actual
filesystems, including hard-linked inputs, partial downloads and retained runs.

Separate Actions runs can interleave preparation and build jobs. Evaluate the
effect on queue time, time to a usable image, fairness, cache reuse, disk space
and memory pressure. Compare per-job scheduling with serializing each complete
workflow. Keep queued work visible and avoid cancelling useful work.

Verify cancellation of queued and running workflows through GitHub Actions
and the CLI/API. Check how cancellation reaches detached systemd workers,
whether locks are released, and what remains on disk. Exercise cancellation
on a disposable runner and document recovery and retry behavior.

Acceptance criteria

- Verify configured retention and actual free-space recovery, including active
  or referenced data.
- Record the concurrency decision and tests for interleaved jobs and delays.
- Verify queued and running cancellation, worker shutdown, lock release and
  safe retry using a disposable environment.

## Serialize builder operations and wait for completion

The stage-before-build lock order already protects active inputs. Make new
requests wait for the active preparation or build to finish before changing
local recipes. Remove the separate 600-second lock-wait limit for normal
contention, while accounting for GitHub Actions job limits.

Run recipe synchronization after the previous operation finishes and before
freshness checks and preparation. Preserve the existing lock order. Keep waiting
visible and cancellable, and report interrupted waits clearly. Handle worker
failure and abandoned operations without starting duplicate builds or modifying
active inputs.

This is a prerequisite for automatic recipe synchronization and for validating
the privilege-separation migration. Coordinate tests with the cache, concurrency
and cancellation assessment.

Acceptance criteria

- A request waits beyond ten minutes and proceeds after the active operation
  finishes without a manual retry.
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

Keep one current recipe for new preparations. After the previous operation
finishes, check the fixed upstream repository's main branch before starting a
new build. Fetch and install the latest recipe when it changes. Use that local
copy for the operation. Do not offer per-job recipe versions. If the freshness
check or update fails, stop with a clear error.

Root-owned snapshots and local verification already exist. Add upstream
synchronization through a root-owned helper with a narrowly scoped NOPASSWD
rule. The helper obtains main from the fixed repository itself. Do not accept
arbitrary recipes, paths or repositories from the runner. Protect main and
workflow changes, and restrict access to the privileged worker. No separate
recipe signing service is planned.

Synchronization depends on serializing builder operations. Preserve immutable
snapshots for prepared runs and define when a new fork is required. System
helper and host configuration changes remain administrative operations through
the existing SSH path. Separate runner and administrative privileges, including
Docker access, before relying on this security boundary.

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

Test fixtures and active build-time recipes have been renamed. The unlocked route was removed. See the [recipe naming migration plan](recipe-naming-migration-plan.md). Installed helper names require a separate compatibility review.

Review the use of `e2` in recipe, script, workflow and configuration names.
The repository currently has one primary build workflow, so the prefix or
suffix may add no useful distinction. Also audit other naming suffixes for
values that are constant across all uses.

Remove redundant names where they carry no meaning. Keep names that distinguish
real variants or roles. Check references, installed helper paths and existing
worker compatibility before renaming, and update documentation and tests with
the implementation.

## Explore a single image for multiple robot variants

Investigate whether one installation image can support multiple PIB hardware
variants, with the operator selecting the robot when writing the image. Prefer
an explicit choice in the Raspberry Pi Imager customization wizard. Evaluate
extending the standard wizard or providing a PIB-specific wizard with current
variant data. If that is impractical, consider selection at first boot. Using
the hostname as an indirect selector is a lower-priority fallback.

Assess feasibility, compatibility and the implications for image size, offline
installation and validation before choosing an approach.

## Design and name per-variant Imager icons

Create robot-face icons with clear model numbers (4 or 5) visible at Imager
list size. Use SVG or PNG and verify the result at small sizes.

Give each image variant its own icon filename and configurable URL, including
`pib4edu`, `pib4advanced`, `pib5edu`, `pib5advanced` and `pib5museum`.
Allow variants to use different artwork even when they share a robot model.
Replace the single generic builder icon name and route with per-variant
assets and mapping. Keep the mapping extensible for new variants.

Use the matching icon in the builder's Imager catalog, GitHub Release
manifests, and the shared manifest published to files.pib.rocks. Update the
publication assets and links as needed. Verify each manifest entry points
to its intended icon and each URL returns the expected image.
