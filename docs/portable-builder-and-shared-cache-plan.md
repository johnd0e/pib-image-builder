# Portable builder and shared download cache

See [experiment status](experiment-status.md) for closed cache and Docker checks and remaining implementation work. The measurements and operator decisions below retain their original scope.

## Goal

Remove dependencies on a predefined host account and reuse verified downloads across builds. Preserve the target image's PIB account and existing immutable run contracts.

## 1. Discover and resolve host settings

- Inventory host-specific assumptions in bootstrap, recipe scripts, privilege wrappers, systemd, sudoers, workflows, skills and tests. Separate host paths from paths inside the target image.
- Infer the build account from the user invoking bootstrap through sudo, and resolve its primary group and home through the system account database. Support an explicit account override for root or service-driven bootstrap. Validate that the selected account exists and is non-root.
- Choose sensible defaults for the staging and cache directories, and allow overrides for storage mounted elsewhere. Discover the backing filesystem and validate capacity and required filesystem capabilities. Keep explicit identity checks for destructive operations.
- Persist only resolved settings needed by subsequent services and privileged commands. Use a root-owned, non-user-writable location for privileged settings, validate paths and reject unsafe ownership or symlinks. Do not execute user-controlled configuration as root.
- Make the target image's SSH public key an explicit input when required. Never copy private keys or silently import the host operator's authorized keys.

## 2. Port provisioning and runtime

- Add a read-only host preflight with actionable capability and storage checks.
- Pass resolved host settings through preparation, build, inspection, publication, recovery and cleanup. Generate systemd units, sudoers and tmpfiles rules for the selected account and paths, retaining narrow privilege boundaries.
- Replace fixed device names and partition UUIDs with validated host identity where appropriate. Retain ARM64 and other build capability requirements until additional platforms are proven. Evaluate x86-64 emulation separately.
- Document migration of the existing host, including preservation of runs, publication state and lock semantics. Keep lock acquisition order consistent.
- Update both builder skills, operator guides and workflow assumptions. Verify that no target-image path is accidentally rewritten.

## 3. Shared download cache

- Add a host-wide cache outside immutable run directories. Use content-addressed SHA-256 objects, metadata, per-object locks and partial downloads. Allow the cache root to be selected during host setup.
- Implement lookup, verification, resumable transfer where supported, atomic publication and explicit last-used timestamps. Serialize concurrent downloads of the same object.
- Start with the base OS archive and GHCR blobs, then integrate pinned model assets and other downloads. Existing Whisper caching is a migration starting point.
- Use upstream hashes or OCI digests when available. Resolve mutable catalogs and tags at each new preparation, then reuse content by identity. Record observed hashes as provenance without assuming a URL is immutable.
- Keep immutable runs self-contained using verified copies or safe hard links. Avoid modifying linked cache objects. Preserve frozen locks and the ability to resume or fork after cache eviction.
- Record cache hits, misses, transferred bytes and verification failures. Preserve offline use of prepared inputs.

## 4. Cache cleanup

- Provide inspection and a simple clear operation for eligible cache entries, with a dry run by default and explicit application.
- Add age-based pruning, a maximum cache size and a target free-space policy. Evict least recently used eligible entries first. Handle stale partial downloads separately.
- Coordinate eviction with downloads and active readers using locks or leases. Never delete run directories, published images, release markers or logs. Reject symlinks and paths outside the cache root.
- Report selected entries, skipped entries and estimated versus actual reclaimed space. Account for hard links and filesystem allocation.
- Keep automatic cleanup opt-in with configurable limits. Run it before downloads only when safe, and report when the target cannot be reached.

## 5. Verification

- Test bootstrap with a non-pib account, non-default paths, invalid settings and unsafe permissions. Confirm target-image account paths remain unchanged.
- Test cache hits, corruption, interrupted downloads, concurrent requests, source resolution and offline prepared-run reuse.
- Test dry-run and applied pruning by age, size and free space, including active readers, hard links and attempts to escape the cache root.
- Run the canonical repository checks and record results. Validate provisioning on a disposable compatible Linux host. Verify cache reuse with targeted fixtures and operation timings. Full cold/warm build comparison is optional post-implementation validation. Physical boot acceptance remains a separate operator-authorized test.

## Delivery order

1. Inventory and host-settings contract.
2. Portable bootstrap and runtime integration.
3. Shared cache with base OS and OCI integration.
4. Remaining asset integrations and cleanup policies.
5. Documentation, skills, migration checks and clean-host acceptance.

## Acceptance criteria

- Provisioning succeeds without a pre-existing host account named pib.
- Host settings are discovered by default and can be overridden when necessary.
- Repeated builds reuse verified downloads; concurrent builds do not fetch the same object twice.
- Cleanup preserves active operations, immutable runs and published artifacts.
- Existing hosts have a documented migration path and all applicable checks pass.

## Implementation details

### Host settings contract

Proposed bootstrap interface: `bootstrap-pib-image-builder.sh --expected-root-partuuid ID [--user NAME] [--stage-root PATH] [--cache-root PATH] [--authorized-keys FILE]`. Resolve the account with `getent passwd` and `id`; prefer an explicit user, then the validated sudo caller. Fail with an actionable message for direct root invocation without a selected account. Derive defaults from the resolved home, keeping the existing stage location for an existing pib installation.

Store a versioned, root-owned settings document under /etc/pib-image-builder. Use a strict parser with an allowlist of keys and absolute paths; never source it as shell code. Validate parent ownership and permissions before privileged use. Treat the build account as trusted to submit builds, but never execute its writable files as root. Audit existing wrapper execution of staged recipes before allowing configurable paths; move privileged executable code into root-owned installation paths or drop privileges before executing user-owned code.

Update scripts/bootstrap-pib-image-builder.sh, recipe/pib-bootstrap-builder, scripts/update-pib-image-builder-helpers.sh, recipe/pib-build-control, the sudoers template, tmpfiles rules and the HTTP service together. Render and validate units and sudoers with systemd-analyze verify and visudo -c before installing. Preserve the existing wrapper allowlist and shared lock ownership semantics.

### Runtime and workflow

Replace host-only paths in prepare-run.sh, ci-prepare.sh, build-image.sh, inspect-build-host.sh, cleanup-failed-build-raw.sh and recover-build-host-space.sh. Audit recipe acquisition, run/fork/build helpers, build-lock validation, publication and manifest generation. Keep /home/pib paths that describe the target image unchanged. Separate the image authorized_keys input from host identity.

Replace hardcoded workflow paths with a host-side unprivileged discovery command or an allowlisted wrapper response. Do not expose arbitrary environment overrides to the privileged wrapper. Preserve recipe-stage then build-lock ordering, systemd worker status and immutable run IDs. Update both skills and host setup documentation with examples for a non-pib account.

### Cache API and lifecycle

Introduce a single cache helper with fetch, inspect and prune operations. Proposed commands are `pib-cache inspect`, `pib-cache prune --older-than 30d --dry-run`, `pib-cache prune --max-size 50G --apply`, and `pib-cache clear --dry-run`. These limits are examples; automatic pruning is disabled until configured.

Use objects/sha256 for immutable content, metadata for provenance and last use, and separate locks and partial files. Use per-key exclusive locks for download and publication; readers hold a compatible lock until the object has been linked or copied. Pruning must acquire the same lock without waiting and recheck eligibility after acquisition. Never unlink lock files while they may be in use. Publish by atomic rename on the same filesystem. Reject unsafe file types. Apply the consumer-specific integrity decisions below, including Docker output checks and no additional model cache-hit verification.

Integrate recipe/pib-acquire-base-os first. If upstream omits a compressed digest, validate extracted identity against official metadata and record the observed compressed digest with its provenance and retain it on cache hits without rehashing the compressed file. Adapt recipe/pib-fetch-ghcr-image.py and acquire-containers to retain verified blobs across successful imports. Reuse the existing Whisper content-addressed entries through a guarded migration. Audit upstream model installers before redirecting their caches; unsupported installers remain isolated until their integrity contract is understood.

Prune by explicit last-use metadata rather than filesystem atime. Select eligible oldest entries until the requested limit is met. Distinguish logical bytes from blocks actually reclaimed, especially for hard-linked run inputs. Skip unknown files and active partial transfers. Restrict deletion to validated cache descendants, without following symlinks. Report unmet space targets without deleting runs.

### Migration and rollback

1. Inspect the existing host and record account, filesystem identity, run roots, published catalog, installed helper hashes and active locks.
2. Generate settings in preview mode. Install root-owned helpers and service definitions only after validating their paths and policy.
3. Leave existing run contents and publication references in place by default. Import verified cache objects without modifying source files.
4. Stop or drain active workers before switching paths or lock identities. Verify the health check and read-only inspection, then resume scheduling.
5. Keep the prior helper versions and settings for rollback. Roll back configuration and services only after confirming no active workers reference the new paths.

### Test matrix and release gates

- Add fixtures for account discovery, explicit override, missing sudo caller, root account rejection, paths with spaces, unsafe permissions and symlink substitution.
- Extend privilege-wrapper, self-healing host, publication, workflow dispatch and space recovery tests. Verify the wrapper cannot be redirected by environment variables.
- Use a local HTTP fixture for cache hit/miss, truncated response, resume, digest mismatch, catalog and tag resolution, and concurrent fetches. Test pruning during fetch and materialization, hard links and dry-run immutability.
- Exercise a non-default host account on a disposable compatible ARM64 Linux host. Verify manifests and offline reuse after cache eviction. Measure individual operations only when their results inform an open decision; do not require a cold/warm build comparison.
- Run the shell suite in [portable builder validation](portable-builder-validation.md) and tests/test-ghcr-docker-load.py. Record exact outcomes and separate static checks from physical boot acceptance.
## Cache integrity assessment, 2026-12-24

Reviewed cache consumers and the selected backend's v0.7.24 installers.
The stored digest identifies the expected object. It cannot establish that
the current bytes still match. Cache locks coordinate cooperating processes
and do not prevent arbitrary writes to the underlying files. OCI run-local
hard links can share an inode with the cache.

| Object | Downstream check | Decision |
| --- | --- | --- |
| Base OS XZ | Full XZ decode checks block CRC64; the extracted image is checked against the official size and SHA-256. | Candidate for removing a redundant compressed-object verification on a cache hit, with mandatory extracted verification and bounded temporary output. |
| GHCR OCI blobs | The fetch helper checks descriptor size and SHA-256 before passing blobs to docker load. The later saved archive and config checks serve different identities. | Decision superseded below by the operator decision on Docker output. |
| Whisper and Supertone files | Prefetch checks pinned file hashes. Files are consumed as model data without a general archive integrity check. | No additional cache-hit model verification is planned. |
| Robot model ZIP | The selected backend installer verifies the pinned archive SHA-256 before extraction. | No additional cache-hit model verification is planned. Existing installer checks remain unchanged. |
| OAK tar.gz | The backend verifies the archive SHA-256 before extraction and verifies extracted files against its manifest. | No additional cache-hit model verification is planned. Existing installer checks remain unchanged. |
| Cached model trees | tree-run holds a lock and passes the tree path to the backend. OAK checks its manifest; other or older installers may differ. | No additional cache-tree verification is planned. Existing consumer checks remain unchanged. |

The base OS archive for the recorded build had no official compressed SHA-256.
The observed compressed digest is used for cache addressing. The official raw
image digest remains mandatory. The acquisition script also computes the
compressed digest for provenance, so bypassing Cache.get verification alone
would leave another full compressed read. Any change must specify whether
that field is a fresh observation or historical provenance.

An isolated WSL fixture confirmed that Cache.get rejects a same-size
corruption and preserves its destination. XZ, gzip and ZIP fixtures detected
a flipped payload byte when fully decoded or tested. A different valid XZ
or gzip file decoded successfully and had a different SHA-256. These fixtures
do not establish Docker's handling of corrupt OCI descriptors.

Prioritize removing duplicate checks only along a path with a guaranteed
later check of the same identity. For base OS, test hit and miss paths with
same-size corruption, a valid wrong archive, truncation, bounded expansion,
interrupted writes and atomic promotion. Keep the official raw digest check.
For pinned model archives, preserve verification before parsing untrusted
archive contents. Benchmark any change against the complete acquisition path
before rollout. The working recipe remains unchanged.
### Docker import experiment, 2026-12-24

The working ARM64 Docker daemon (overlayfs) was tested with three small,
uniquely tagged synthetic OCI archives. No containers were started.
The valid control loaded and saved successfully. Two other archives retained
the original layer descriptor and supplied a bit-flipped layer or a different
valid gzip layer of the same size.

| Case | docker load exit | docker save exit | Expected layer present in export |
| --- | ---: | ---: | --- |
| Valid | 0 | 0 | Yes |
| Bit flip | 0 | 0 | No |
| Wrong valid layer | 0 | 0 | No |

For both corrupt cases the daemon reported `Error unpacking image` and
`content digest ... not found` while still reporting a loaded tag and returning
zero. The saved archive lacked the expected compressed and raw layer hashes.
The uniquely labeled test images were removed by verified ID after the test.


### Operator decision, 2026-12-24

For future implementation, inspect Docker load output for errors as well
as checking its exit status. Treat reported unpacking or content digest
errors as failure even when Docker returns zero. The operator accepts the
limitations of relying on Docker's output and elects to forgo a separate
full cache-hit OCI hash pass. Validate output handling with the corrupt
fixtures above and ensure failed imports cannot be promoted or reused.

Do not add independent cache-hit integrity checks for model files,
archives or trees. Existing upstream installer checks remain in place.
This decision can be revisited if failures or requirements change.

These are planning decisions. The working recipe remains unchanged.

## Source freshness and optimization documentation decisions

Resolve the Raspberry Pi Imager catalog and tagged GHCR manifests for each
new preparation. Reuse base OS archives by the official extracted-image
SHA-256 and GHCR blobs by their descriptor digests under the Docker handling
decision above. Preserve frozen inputs for prepared runs and forks.

Keep the observed compressed Base OS SHA-256 as historical provenance on
cache hits. Retain the official extracted-image size and digest check.
Record the original archive provenance accurately. If the catalog changes
the compressed size for the same extracted digest, treat the size mismatch
as a cache miss and fetch the current archive.

Keep small installers and signing keys, including Hermes and the Docker,
Tinkerforge and Rospian APT keys, outside the shared cache. Fetch them live
where the existing installation requires them. Pinned model release assets
need no URL freshness timer. Do not introduce a generic TTL or stale-source
fallback. Revisit this policy if a real cache consumer requires it.

### Documentation deliverable

Add docs/build-optimizations.md before completing the cache rollout. List
the optimizations actually used, their rationale and expected benefits,
their applicability and limitations, and the checks that remain in place.
Cover content reuse, source resolution, historical hashes, Docker output
handling, model cache policy, and any implemented Base OS read reduction.
Describe failure and recovery behavior, including stale sources, partial
imports and cache eviction. Separate measured results from estimates and
link to the validation evidence and this plan. Update the documentation
index where applicable. Keep proposed optimizations clearly marked until
implemented and verified.

## Measurement scope

Do not repeat full-build comparisons to demonstrate that cache reuse saves downloads. Time the remaining Base OS compressed-file hash and required extraction/verification on representative files, recording size, environment and cache effects. Docker output handling and model verification decisions are already accepted; test their behavior during implementation without repeating performance benchmarks. Record results here and distinguish observed timings from estimated savings.

### Base OS targeted measurement, 2026-12-24

Measured the official 2026-12-24 Raspberry Pi OS 64-bit archive in WSL
(xz 5.8.3, Windows NTFS via /mnt/c). The archive was 1,186,986,032 bytes
and the extracted image was 5,821,693,952 bytes. The raw SHA-256 matched
the official catalog.

| Operation | Elapsed |
| --- | ---: |
| Compressed SHA-256, first read | 6.108 s |
| Compressed SHA-256, second read | 6.231 s |
| xz -T0 extraction to temporary file | 97.917 s |
| Extracted image SHA-256 | 46.366 s |

These are workstation measurements with OS caching uncontrolled. They do
not predict ARM64 or Linux-native filesystem timings. Avoiding one separate
compressed hash pass could save roughly 6 seconds in this environment.
Cache helper verification may perform additional reads and needs separate
accounting when implementing the change. The temporary raw image was removed.
No full build comparison was performed.

### Base OS cache-hit validation experiment, 2026-12-24

An isolated WSL fixture used an 8 MiB payload and XZ with CRC64. The
prototype skipped compressed SHA-256, extracted to a temporary file with an
output-size bound, then checked the exact raw size and SHA-256 before atomic
promotion. The valid archive passed. A bit flip and truncation failed in
XZ, a valid wrong archive failed the raw SHA-256 check, and oversized and
undersized output were rejected. The prior destination survived every
failure and temporary files were removed.

Decision: a cache hit can skip the compressed-file hash if the official raw
size and digest remain mandatory before promotion. Preserve the observed
compressed hash as historical provenance. Retain safe cache path and size
checks. Implement and test bounded temporary output and cleanup in the
actual acquisition path before rollout. This fixture establishes behavior,
not production performance; the separate full-size timing above measures
the cost of the redundant read. The working recipe is unchanged.

## Implementation sequence for the accepted optimizations

Implement in the order below. Use isolated cache roots, run directories and
network fixtures for automated checks, and a disposable ARM64 Docker daemon
for the import check. Each step should pass its focused checks before the
next step ships. Full cold and warm image builds are outside this rollout.

### 1. Base OS archive and manifest

- Add a Base OS-specific entry point in `recipe/pib_download_cache.py` and
  wire it into `recipe/pib-acquire-base-os`. For catalog entries without an
  official compressed digest, look up the alias by official raw SHA-256.
  Under the existing alias and object locks, validate the alias and original
  archive provenance, reject unsafe paths, check the selected compressed
  size if supplied, and materialize the candidate privately. Missing or
  incomplete metadata, a pruned object, or a size mismatch is a miss. Keep
  generic cache verification and the path for an official compressed digest
  in place.
- Return structured acquisition metadata to the recipe. On a hit, use the
  stored compressed SHA-256 and source from the original verified archive.
  Remove both the alias lookup's compressed hash pass and the recipe's
  separate compressed hash pass on this path. On a miss, calculate and store
  the observed compressed digest and source for the newly verified archive.
  Keep current catalog selection separate from archive origin in
  `base-os.json`. Add an explicit compressed digest status to distinguish
  a historical digest on a hit from a digest computed during this
  preparation. Preserve the existing `download_sha256_verified` field
  and allow prepared runs and forks to read older manifests without the
  new status. The SD capture pipeline records an analogous status for
  [previously recorded source hashes](https://github.com/pib-rocks/image-pipeline/blob/6a30a1b0ee117bbb68e41d82a0854eaf6f0e2beb/wsl/build-pib-image.sh#L705-L745).
- Decode through a bounded stream into a same-directory temporary raw file.
  Count and hash raw bytes as they are written. Reject a chunk before
  writing it if it would exceed the official raw size. Read to the end of
  the stream and require decoder success, exact raw size and the official
  raw SHA-256 before atomically promoting the validated file. The SD
  pipeline provides a [streaming hash pattern](https://github.com/pib-rocks/image-pipeline/blob/6a30a1b0ee117bbb68e41d82a0854eaf6f0e2beb/wsl/hash-image-stream.py#L6-L18).
  Its length check runs at EOF, so the builder needs its own pre-write
  bound for XZ. Use the same validation on hit
  and miss, and publish a new cache alias only after validation. Adjust the
  entry point's upfront cleanup and failure traps so a failed attempt keeps
  any previously published destination and clears only its own temporary
  output. Write the new manifest and lock checksum after successful
  validation. Handle unknown compressed size as absent.
- On failed validation of a cached candidate, invalidate the matching alias
  and suspect object under the same locks after confirming they still point
  to the failed entries. Retry once with a fresh download of the current
  selection. Reuse download partials only when tied to the same archive
  source and expected metadata. A malformed complete download, a second
  validation failure, or a filesystem error stops preparation. Keep only
  valid resumable partials and report the stage and reason.
- Extend `tests/test-portable-builder.py` and exercise the recipe entry point
  with a synthetic catalog and archives. Cover the cold miss and warm hit,
  prove zero transfer and zero full compressed hash passes on that hit, and
  verify historical provenance when the catalog URL changes. Cover changed
  compressed size, a catalog entry with an official compressed digest,
  missing or malformed alias metadata, unsafe files, same-size corruption,
  a valid wrong archive, truncation, over- and undersized raw output,
  interruption and atomic promotion. Independently hash and measure the
  promoted raw file in the fixture and compare against fixed fixture
  expectations and the emitted manifest. Use an independent oracle like
  the [SD pipeline fixture](https://github.com/pib-rocks/image-pipeline/blob/6a30a1b0ee117bbb68e41d82a0854eaf6f0e2beb/wsl/tests/test-image-pipeline.sh#L46-L73).
  Verify that oversized decoded data never grows the temporary file beyond
  the declared limit, even before cleanup. Assert the destination, temporary
  files, manifest and lock state on failures.

### 2. Docker load and OCI cache

- First change `recipe/pib-fetch-ghcr-image.py` to validate Docker load
  status and output while keeping current blob verification. Drain both
  output streams during the streamed tar write, or capture merged output
  in a temporary log, so a verbose import cannot block writing the tar.
  Keep diagnostics on stderr and the registry digest as the only success
  value on stdout. Reject nonzero exit, a broken stream and the observed
  unpack or content-digest errors even when the status is zero and Docker
  prints a loaded tag. Match the known diagnostic forms with fixture
  coverage for normal output.
- Treat a load as unapproved until that gate passes. Use an attempt-owned
  staging tag and promote it to the selected tag only after success, with
  cleanup of attempt-owned refs and run-local OCI links on failure. Preserve
  any prior selected tag. Keep the caller's platform and export checks and
  block digest recording, archive publication and build-lock advancement
  after a rejected load. Preserve the existing failure propagation through
  `recipe/pib-acquire-containers`.
- After those checks pass, remove the full SHA-256 read on OCI cache hits
  in `fetch_blob`. Retain descriptor, safe-file and exact size checks,
  per-object locking, and full digest validation before promoting new or
  completed partial downloads. On a rejected import, discard identified
  suspect cache hits under the matching object locks after confirming their
  identity. If the diagnostic identifies no blob, quarantine the unchanged
  cache hits used by that attempt so the next attempt downloads them again.
  Keep the original error and let the next preparation retry with live tag
  resolution. Avoid pruning the daemon or replacing entries produced by
  concurrent workers.
- Extend `tests/test-ghcr-recovery.py` with mocked exit and output cases,
  including zero with each observed error, nonzero, a broken pipe and a
  successful import. Check diagnostics, cleanup and absence of a success
  digest on failure. Cover a warm reuse without rehashing, size mismatch
  and a cold or resumed digest mismatch. Extend
  `tests/test-ghcr-docker-load.py` with the valid, bit-flip and same-size
  wrong-layer archives. Assert that failed imports cannot be exported or
  published by the preparation path and that a pre-existing target tag
  survives. Remove only uniquely owned test images.

### 3. Source resolution and model policy

- Keep catalog and tagged GHCR lookups live for each new preparation,
  including a warm cache. Use the resolved raw digest or OCI descriptors to
  look up reusable bytes. Fail new preparation when required source
  resolution fails. Prepared runs and forks continue using their frozen
  inputs. Keep live small installer and signing-key downloads, and continue
  using pinned model assets with their existing acquisition and installer
  checks. Leave model cache-hit checks and source expiry policy as they are.
- In the existing portable builder and GHCR fixtures, change a catalog
  selection and move a tag between preparations against the same cache.
  Verify fresh source requests, reuse of unchanged immutable bytes and
  fetching of changed digests. Simulate an unavailable source with a
  populated cache and verify the preparation fails. Exercise the frozen
  prepared-run or fork path with network access disabled. Verify existing
  model and variant checks without adding a model hash pass.

### 4. Validation, documentation and release

- Run the focused commands in `docs/portable-builder-validation.md` for the
  changed portable builder and GHCR tests, including the Docker-backed
  check on a disposable daemon, then run the applicable canonical suites.
  Record revision, exact commands and results. Check changed Bash files for
  syntax and LF endings, compile changed Python files and run
  `git diff --check`. Record the proven number of eliminated reads and
  reference the measured Base OS timings above. Use isolated stage-level
  checks for the rollout gate.
- Add `docs/build-optimizations.md` and link it from the root README and
  portable builder guide. Document the shipped behavior, rationale,
  eligibility and retained checks for each optimization. Explain historical
  Base OS provenance, live resolution and source failure, Docker diagnostic
  limitations and partial-import handling, cache invalidation and recovery,
  and model cache policy. Label timing measurements and estimates and link
  to this plan and validation results.
- Release in the same order, with the Docker success gate deployed before
  removal of OCI hit hashes. Keep manifest readers compatible with frozen
  runs. If a stage fails its gate, hold the next stage and revert that
  stage's recipe change if needed. Keep the Docker success gate when
  restoring OCI hash verification. Leave existing build locks and prepared
  inputs available for their original runs.

### Docker output gate implementation, 2026-12-24

The GHCR helper now loads into a unique staging tag, checks the exit status
and known unpack/content-digest diagnostics, and tags the selected reference
only after acceptance. The attempt tag is removed on success and failure.
The mocked recovery suite covers a zero-exit error with a loaded message.
The Docker-backed fixture now includes corrupt layers and checks that the
previous selected tag survives.

The local recovery suite passed seven tests in WSL. The Docker-backed
fixture could not run without a usable daemon. Keep OCI cache-hit SHA-256
verification until that gate passes on the deployment daemon. Model policy
remains unchanged. The [optimization guide](build-optimizations.md) describes
the current boundaries.
### Docker-backed validation on the ARM64 builder, 2026-12-24

The updated `python3 tests/test-ghcr-docker-load.py` passed on the pinned
builder (aarch64, Docker driver overlayfs). The valid control loaded and
exported successfully. Both a bit-flipped layer and a different valid gzip
layer of the same size produced unpack/content-digest diagnostics and were
rejected before promotion. The existing selected tag retained its image ID.
The test removed its unique tags and the isolated staging directory.

An initial fixture reused the control layer and Docker satisfied it from its
content store. The corrected test uses unique expected layers for each case.
The shared OCI cache-hit hash removal and its invalidation/recovery tests
remain separate work. No production recipe or publication was deployed.
### Shared OCI cache-hit implementation, 2026-12-24

Shared OCI hits now use regular-file identity, size and recorded digest
metadata without a full SHA-256 read. New downloads and completed partials
still require a digest check. Rejected imports invalidate matching unchanged
hits under the object lock, or all unchanged hits from the attempt when the
diagnostic identifies no matching digest. A later preparation downloads the
invalidated objects. Concurrently changed objects are preserved.

The WSL GHCR recovery suite passed ten tests, including no-rehash hits,
same-size corruption, selective invalidation and concurrent replacement.
The ARM64 builder Docker fixture passed with overlayfs. It rejected a
corrupted shared hit, preserved the selected tag, and successfully imported
the verified redownload. Only isolated cache objects and unique test tags
were used. The production recipe was not deployed.
### Base OS provenance and recovery implementation, 2026-12-24

The Base OS path without an official compressed digest now reuses a matching
archive and its recorded source and digest. The manifest distinguishes
historical and newly observed digests. The official raw size and SHA-256
remain mandatory. A failed extraction triggers a bounded independent archive
check only for a historical hit. A confirmed invalid archive is invalidated
under the image and object locks if its identity is unchanged, and the
current selection is downloaded once. Filesystem failures stop the attempt.
Partial downloads are keyed by source and expected metadata.

The WSL portable suite passed 40 tests and the GHCR recovery suite passed
10. The Base OS fixtures covered changed catalog URLs, same-size corruption,
successful recovery, a failed redownload, source-bound partials, absent
archive size and destination collisions. Bash syntax, Python compilation,
recipe source completeness and git diff checks passed. No live catalog or
production cache was modified during these tests.