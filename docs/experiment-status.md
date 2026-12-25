# Experiment status

Use this index before repeating an experiment. A closed result applies to
the scope stated below. Reopen it when the relevant implementation, platform
or requirement changes, or when new evidence contradicts the result.

## Closed

- **Cache eviction and partial cleanup**  - isolated ext4 pressure test recovered
  25,168,896 bytes, skipped a locked object and preserved retained hard links.
  Thirteen Linux cache tests passed. Fresh, stale and locked ordinary/image
  partials and the rendered preparation prune hook passed. The hook used the
  configured policy on a private cache; free space was already above target.
  See [results](worker-retention-scheduling-cancellation-checks-results.md).
- **GHCR Docker store compatibility**  - the synthetic OCI fixture failed on
  classic overlay2 and passed load, platform and saved-config checks on the
  containerd store. See [Docker results](portable-builder-validation.md#ghcr-docker-load-acceptance-2026-12-24).
  Live registry access, full-size import, hosted CI and first-boot recovery
  were outside this experiment.
- **Optimization measurements**  - full-size ARM64 compression/hash, XZ and
  cache-copy trials are recorded in the [optimization assessment](build-optimization-assessment.md).
  Compression reduced median stage time by 22.4% with higher CPU use.
  XZ results varied. The generic cache now verifies during the copy and still needs an exact-implementation benchmark. The [complexity review](optimization-complexity-review.md#base-os-cow-before-shrink-and-pimod)
  records six historical PIMOD stage durations. Repeat measurements when
  evaluating a specific change.
- **Documentation structure assessment**  - inventory, dependencies and
  recommendations are recorded in the [review](documentation-structure-review.md).
  Further restructuring is a separate change.
- **Naming source and worker cutover**  - source merged in PR 33. The authorized
  worker passed preflight and the fresh pib5edu canary
  `20261224T194821Z-v0.7.24-412643`; the runner returned online and workflows
  were enabled. The [cutover plan](e2-host-cutover-plan.md) records the scope.
  Rollback and physical first boot were not exercised in this cutover.

## Open acceptance

- **Serialization**  - implementation and normal ARM64 build passed. Test real
  contention, waiting cancellation, active failure/stop, lock release and retry
  on a disposable systemd worker. The former 600-second limit has controlled-clock
  coverage. See the [acceptance experiment](builder-admission-plan.md#acceptance-experiment).
- **Actions scheduling and cancellation**  - compare per-job and workflow-wide
  scheduling and verify queued/running cancellation and detached worker outcomes
  in a separate lab repository and runner. See [the plan](worker-retention-scheduling-cancellation-checks-plan.md).
  Historical job gaps do not establish fairness or cancellation.
- **Optimization rollout** - `stream_zstd_hash=0`, `stream_xz_hash=0`,
  `cow_variants=0` and `decoded_base_cache=0` remain the frozen defaults.
  Qualify integrated streaming Zstandard and compare non-seed COW against
  file copy with identical compression settings. The prior education-pair
  build passed correctness checks. XZ remains conditional. Decoded full-copy
  caching, protected hardlinks and pre-shrink Base OS COW are deferred.
  Independent validator reads remain in place. See the
  [complexity review](optimization-complexity-review.md) and
  [rollout gates](build-optimization-assessment.md#rollout-decisions).
- **Integrity handling**  - the GHCR helper checks Docker's exit status
  and scans output for known unpack and content errors. The shared cache
  policy and production acceptance scope are in the [cache plan](portable-builder-and-shared-cache-plan.md).
- **Physical first boot and rollback**  - verify on authorized hardware when
  accepting a new image or performing a rollback. A successful build alone
  does not establish either result.

## Deferred decisions and implementation

Use the [backlog](backlog.md) for owner decisions and implementation work.
Privilege/network isolation, trusted recipe synchronization, external publication,
shared installer scripts, multi-variant images and icons remain separate tasks.
Broad Docker recovery and x86 emulation are deferred until their stated triggers
apply. No repeat experiment is implied by these backlog items.
