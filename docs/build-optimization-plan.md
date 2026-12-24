# PIB image build optimization plan

Current decisions and open rollout gates are summarized in [experiment status](experiment-status.md). Full-size ARM64 measurements supersede the earlier synthetic trials; do not repeat them without a specific change or new evidence.

## Goal

Reduce preparation and build time, NVMe traffic, and peak disk use on the dedicated ARM64 builder. Preserve the frozen-run contract, image preflight, compressed and extracted image identity, and Raspberry Pi Imager compatibility. The changes and numeric gates below are proposals. The initial plan contained no measurements. See the synthetic experiment results below.

## Current behavior

- The locked build runs PIMOD once per matrix to create a common seed. Its recipe starts from verified Raspberry Pi OS Desktop ARM64, sets the recipe directive `PUMP 40G`, installs the ARM64 environment and PIB payload in a chroot, then shrinks the seed in place with pinned PiShrink and checks it. Each non-seed variant uses `cp --reflink=auto --sparse=always`, mounts the copy to set the variant and embedded provenance, and passes its own preflight. Reflink depends on the backing filesystem. When sharing fails, the sparse copy still has to read and copy data. The seed has a 45 GiB headroom check and variants have a 30 GiB check. [Locked build](../recipe/pib-build-e2-locked-variants), [Pifile](../recipe/pib-blockly-e2-locked.Pifile), [variant helper](../recipe/pib-e2-set-image-variant), [preflight](../recipe/pib-e2-image-preflight).
- Every variant already uses `zstd -T0 -3`. The builder then reads the raw and compressed files separately to compute their SHA-256 values. Candidate resume is a metadata check. Release-manifest generation independently hashes compressed bytes from disk and uses recorded extracted identity, with a decode fallback for older manifests. Publication-access repair independently hashes the candidate when that action is invoked. These checks serve different stages. [Locked build](../recipe/pib-build-e2-locked-variants), [manifest generator](../scripts/create-release-manifest.py), [privileged wrapper](../recipe/pib-e2-ci-runner-privileged).
- The content-addressed download cache already supports object locks, partial transfers, verification, eviction, and reuse of base OS archives and OCI blobs. Base acquisition materializes an archive, hashes it, extracts it with `xz -T0 -dc`, and compares extracted length and SHA-256 with official metadata. A miss without an official compressed digest first decodes the archive in the cache helper to establish the extracted identity. Forks already hard-link prepared input trees. [Base OS acquisition](../recipe/pib-e2-acquire-base-os), [cache implementation](../recipe/pib_download_cache.py), [shared cache guide](portable-builder.md#shared-cache), [fork helper](../recipe/pib-e2-fork-prepared-run).
- The SD conversion pipeline already uses a read-only loop origin, a device-mapper COW snapshot, and a checked PiShrink adapter. It streams the resulting byte range through raw SHA-256, compression, and compressed SHA-256 without materializing a second raw file. Ordinary Zstandard is the default. Seekable output and full archive readback are separate opt-ins. This is a reference implementation for the builder. The builder's variant stage starts from an already shrunk seed and does not need the SD pipeline's shrink adapter. [SD build and compression path](https://github.com/pib-rocks/image-pipeline/blob/6a30a1b0ee117bbb68e41d82a0854eaf6f0e2beb/wsl/build-pib-image.sh), [stream hash helper](https://github.com/pib-rocks/image-pipeline/blob/6a30a1b0ee117bbb68e41d82a0854eaf6f0e2beb/wsl/hash-image-stream.py), [seekable output guide](https://github.com/pib-rocks/image-pipeline/blob/6a30a1b0ee117bbb68e41d82a0854eaf6f0e2beb/SEEKABLE_ZSTD.md).

## 1. Measure the baseline on a dedicated ARM64 worker

1. Use a disposable builder with the same ARM64 hardware class, NVMe layout and filesystem as the normal worker. Record CPU count and affinity, memory and swap limits, cooling and throttling, kernel, storage and mount options, tool versions, worker revision, and enabled services. Keep storage headroom, service load and network conditions comparable. Record actual reflink capability with an explicit same-filesystem probe and record which copy path was used. Keep production locks, runs, downloads, devices and publication separate from the experiment.
2. Freeze the same OS metadata response and archive, application commits, OCI and asset identities, APT repository snapshot or fixture with identical signed indexes and package versions, recipe dependencies, profile, variant order, and tool pins. Use fresh run IDs with matching input digests. Use a single seed build, the normal Pi 4/Pi 5 education pair, and all variants, with a representative run for each Smart Chats profile. For clone, codec and recovery tests, start with the exact same preflighted raw seed or candidate. Compare separately built images by filesystem and provenance contracts where timestamps or ext4 journal bytes can differ.
3. Run paired baseline and treatment rounds in alternating order. Start with at least three pairs per relevant case and repeat when the difference approaches run-to-run variation. Distinguish cold persistent download, Docker, and package caches from a warm repeat, and distinguish page-cache state from both. Use disposable cache namespaces, equal initial cache snapshots and worker-local page-cache controls. Include warm persistent caches with cold page cache for disk-read tests. Test prepared-run build and retry separately from fresh preparation. Use a controlled mirror for measured download tests and report HTTP transfer time and bytes separately.
4. Record stage and end-to-end wall time, elapsed time excluding and including lock waits, process/cgroup user and system CPU time, peak RSS, swap and thermal throttling. Record worker I/O accounting and backing-device read/write bytes, throughput, queue depth, service time and I/O wait. Sample available space and allocated blocks for seed, variant, overlays, inputs and output, alongside logical file sizes and COW high-water marks. Capture compression and decode throughput, artifact sizes, APT/download metrics, fsck time and startup/cleanup duration. Use `STAGE_START`, `STAGE_END` and `E2_RESOURCE_USAGE` where present. Add instrumentation as a separate patch and quantify its overhead before changing behavior. Include writeback completion and identical integrity work inside both timed paths.
5. Keep raw samples, medians, ranges and paired differences. As a starting gate, require at least 5% median end-to-end improvement in the affected lane, or at least 10% lower target-stage time or physical read/write bytes or peak allocation, with at most 5% end-to-end regression in the other tested cache state. Require the effect to exceed baseline variation. Section-specific gates below also apply. Review any threshold changes before the paired tests. [Runner operations](runner-operations.md).

## 2. Hash both streams during image compression

**Priority P1.** Replace only the two producer-side rereads in the locked matrix. Feed the preflighted raw file, or later a mapper of known size, through a bounded counting SHA-256 filter into Zstandard. Hash and count the encoder output as it is written to a same-filesystem temporary candidate. Reuse the SD pipeline's filter design in a frozen builder-owned helper. Propagate every pipeline exit, confirm the expected input length and the output length on disk, and require successful close before emitting digests, sidecars and PASS evidence. Preserve the non-overwriting candidate contract and stage-specific errors. Benchmark `--stream-size` with the exact byte count where supported so the standard frame can retain its content-size field. Keep `-T0 -3` fixed initially. Stdin framing and filter overhead can change size or throughput. [Zstandard CLI reference](https://github.com/meta/zstd/blob/dev/programs/zstd.1.md).

Compare the current file encoder plus separate hashes with the filter pipeline against the same seed and non-seed image. Measure physical reads with cold pages, CPU and wall time with warm pages, compressed size and peak RAM. Outside the timed runs, independently reread the archive and decode it to compare both lengths and hashes against the manifest and original raw bytes. Cover truncation, short reads, killed processes, short writes and ENOSPC. Require identical extracted bytes, a standard artifact no more than 1% larger than baseline, no incomplete PASS, and passing Imager checks. Preserve independent downstream readbacks. Revert to file compression plus post-write hashes for new runs if framing, compatibility, failures or the performance gate regress.

## 3. Hash the base image during XZ extraction

**Priority P1 after the stream helper.** In base acquisition, count and hash decoded bytes as they are written to the run's temporary image. Bound output by official extracted length. Preserve decoder completion, size, official hash and compression/download provenance checks before renaming the image and updating the lock. Preserve the official compressed hash check where available. When it is absent, continue to require the official extracted hash and size, recording the observed compressed digest. A later change may let the cache miss path validate and materialize the decoded image in one pass so it can commit the alias and run input after the same validation. Keep resumable partial download handling and per-object locking intact through this change. XZ already requests automatic threading. Actual parallel decoding depends on archive block layout and memory limits. [XZ manual](https://tukaani.org/xz/man/xz.1.html).

Compare current and streaming acquisition for both metadata cases on cache hits, misses and resumed downloads. Report decoder CPU and RSS, physical reads and writes, and verify whether the no-compressed-digest miss really drops from two decodes to one when the later change is enabled. Reject truncated archives, wrong archive or decoded hashes, wrong sizes and outputs over the limit. Require the same lock and offline build behavior under eviction. Roll back the alias/extraction integration independently if partial recovery, cache integrity or timing regress.

## 4. Avoid cache materialization copies where safe

**Priority P1 for verify-and-copy in one pass, P2 for sharing or a decoded cache.** Today `Cache.get` hashes then copies, while `put` checks the source, copies and checks the destination. First measure copy and digest work independently. Test one pass for hashing and writing a private temporary destination, with a verified length and atomic placement. Keep an independent check where a different consumer requires proof of bytes at rest. Next compare a verified reflink and an atomic same-filesystem promotion of an already verified private object. Use plain verified copies across filesystems and wherever ownership, filesystem support or isolation requires them. Evaluate caching decoded base images separately, keyed by official extracted SHA-256 and length. Include the extra storage, integrity reads and eviction costs in that comparison.

Keep every prepared run self-contained after cache eviction. Allow hard links only if all aliases and containing directories prevent unauthorized inode writes, including chmod/chown paths and already-open writable descriptors. Prefer reflinks or copies when independent ownership or write access is needed. Audit current fork aliases and consumers before extending that pattern. Never share a writable PIMOD target, variant raw, or candidate with the cache. Use validated descriptors, enforce regular-file and path boundaries and serialize verification, materialization, replacement and pruning using the existing lock order. Preserve object and alias validation and corruption recovery. [Cache implementation](../recipe/pib_download_cache.py), [fork helper](../recipe/pib-e2-fork-prepared-run).

Compare baseline copies, single-pass copies and verified reflinks on the normal topology and on a cross-filesystem fallback. On warm repeats measure cache hit CPU, physical traffic, allocated blocks, transferred bytes and prune reclaim. Test corruption, concurrent prune/read, symlink substitution, mutation after materialization, partial writes and prepared-run reuse after eviction. Require no writable sharing across cache and run boundaries, same locked digests and meaningful net savings after counting retained decoded objects. Restore copies and existing cache schemas as the fallbacks.

## 5. Use device-mapper COW for non-seed variants when copying is costly

**Priority P2 after Sections 1 and 2.** Keep the seed immutable and attach it through a read-only loop. Create a per-variant COW backing file and exact-length mapper. Add a guarded internal image-source interface that supplies verified partition devices for a worker-owned file or mapper. Reuse the current variant edits and complete preflight, including filesystem checks, with explicit writable and read-only phases. Feed the mapper's exact seed byte length into the compression/hash pipeline after unmounting and flushing writes. Prototype this only after the shrink step. A single-variant build needs no overlay. Device-mapper snapshots can become invalid if their writable store fills. Sparse backing also requires physical space for changed chunks, metadata and concurrent output. [Linux device-mapper snapshot documentation](https://docs.kernel.org/admin-guide/device-mapper/snapshot.html).

Check kernel support, sector geometry, origin identity, capacity and COW status, including after mutation and before artifact promotion. Keep the current capacity gates until bounds are characterized. Use the existing privileged worker and serialization. Reject arbitrary device paths, record ownership and mapping identity per run, and clean up mount, partition mapping, mapper, then loop devices and overlay. Exercise INT/TERM and forced-stop recovery. If teardown fails, preserve identifiable state for guarded recovery. Permit fallback to the file-copy lane before variant writes begin. Recover a partially mutated or invalid snapshot explicitly.

Compare verified reflink, sparse-copy fallback and COW on the same seed and representative variants. Measure clone/setup time, writes, allocated and changed blocks, compression read throughput and cleanup. Force small-COW overflow, full backing storage, cleanup failure and missing kernel support; verify the source digest and absence of stale resources after recovery. Compare partition geometry, embedded variant and provenance, read-only preflight, and offline first-boot results. Require clear savings on the deployment filesystem, with the verified-reflink result as the reference where available. Otherwise retain `cp --reflink=auto --sparse=always` and the existing guardrails.

## 6. Profile PIMOD, package setup and the I/O-heavy steps

**Priority P1 for profiling, P2 for measured changes.** Time PIMOD base copy/growth, mounts, APT operations, app setup, payload and OCI installs, finalization and PiShrink separately using the pinned worker and existing APT diagnostics. The Pifile has a bootstrap APT update/install sequence. The OS helper updates again, installs another package group, then introduces the PIB repository before another update/install. ROS and Python setup also run within the seed build. Attribute network, dpkg unpack/triggers, application setup, zeroing and writeback costs before choosing a change. [APT diagnostics](../recipe/pib-e2-apt-diagnostics), [OS packages](../recipe/pib-e2-os-packages), [app setup](../recipe/pib-e2-build-apps).

- If repeated downloads dominate, test a worker-local mirror or verified package download cache with the same signed indexes, package versions, architecture and repositories. If repeated index refresh dominates, test combining only steps that use the same sources and need no intervening refresh. Keep repository changes, apt sandbox permissions, signature checks and failure reporting intact. Review installed package and Python inventories, service enablement, source and key hashes, and existing installer parity before adoption. A reusable prepared base layer is a later option only if its cache key covers the OS digest, pinned recipes, dependency snapshots and tool versions, and the layer excludes per-run credentials and state.
- If host I/O dominates, isolate copy/growth, embedded OCI archive copying, PiShrink checks and zeroing, and per-variant global `sync`. Compare a scoped filesystem flush only if the resulting write and unmount ordering has equivalent durability. Measure any smaller seed growth or sparse-copy change against the complete seed workload and a worst-case space fixture. Preserve filesystem integrity, first-boot expansion, offline startup, cleanup and shrink semantics.
- Compare unmodified and one-change builds with identical signed package inputs in cold and warm cache conditions. Measure per-step time, package requests, CPU and device bytes, then compare full wall time and peak allocation. If inventories or filesystems differ unexpectedly, worker failures increase, or the gain stays within noise, keep the existing PIMOD/apt sequence and capacity gates. [Installer parity](installer-parity.md), [host setup](host-setup.md).

## 7. Reduce repeated archive and recovery I/O

**Priority P2 for seed recovery, P3 for archive and validation changes.**

- Current seed recovery decodes a candidate to a regular raw file after checking candidate metadata. Evaluate sparse decode into a temporary file with explicit decode exit, exact extracted length and hash checked against the candidate manifest. Preserve preflight and require strong evidence at the point where a recovered seed feeds another variant. Compare current and sparse recovery for the same candidate, including corrupted archives, short writes and interruption. Require identical raw digest, hole-sensitive allocation savings and safe retry. Fall back to the existing file-based recovery with equivalent validation when sparse output is unavailable. [Seed recovery](../recipe/pib-build-e2-locked-variants).
- Preparation exports OCI images with `docker save`, inspects the archive and hashes it. The tar is copied into the image and read by variant preflight and offline first-boot Docker import. The payload is already streamed from a normalized tar into Zstandard, but its archive is hashed again. Measure these costs and distinguish verification from data movement. First trial in-flight hashing when writing new tar or payload artifacts, preserving independent checks and tar validation from disk. Consider a different OCI archive representation only as a separate contract change with required list, tag, digest, manifest, and offline load checks, including first-boot retry and deletion after successful import. Undo archive changes if Docker load, target boot time, existing prepared runs or end-to-end metrics regress. [OCI acquisition](../recipe/pib-e2-acquire-containers), [payload preparation](../recipe/pib-e2-prepare-payload), [image preflight](../recipe/pib-e2-image-preflight), [first boot](../recipe/pib-e2-first-boot).
- Count full-file validation reads at preparation, privileged build admission, frozen worker startup and publication, separating the routine path from optional repair and legacy decode. Merge work only within the same trust boundary on the same protected bytes. A cross-stage handoff needs immutable, trusted storage and an explicit threat and corruption review. Require fresh content verification or equivalent protected-storage evidence at each retained trust boundary. Prefer retaining independent checks until measured cost justifies a verified design. Compare identical normal and interrupted runs; require rejection of changed, truncated, swapped or stale artifacts and preserve Imager's two hash and size pairs. [Locked input validation](../recipe/pib-e2-validate-build-lock), [manifest generator](../scripts/create-release-manifest.py).

## 8. Evaluate codec tuning and optional seekable output

**Priority P3 after the ordinary stream path is stable.** Treat seekability as a way to reduce random-access inspection time. Keep ordinary output as the baseline. Compare `zstd -T0 -3` against explicit thread counts only if CPU scaling, memory pressure or thermals warrant it. Test other levels separately with an agreed size ceiling. If inspection time is worth measuring, compare the ordinary stream with opt-in `t2sz` at level 3 and the SD pipeline's 8 MiB frame size. Record encoder version, frame settings, compression time and size, sequential decode throughput, and cold/warm random-read time with the inspection reader. Propose a separate opt-in gate of at least twice the cold random-read throughput on the inspection workload, at most 5% larger artifacts and at most 5% slower sequential decode. Set the inspection workload and limits before measuring. The SD pipeline's check uses optional `zstd -t`. Benchmark full decoded-length and digest comparison as its own validation cost, preserving existing required gates for every option. [SD pipeline seekable guide](https://github.com/pib-rocks/image-pipeline/blob/6a30a1b0ee117bbb68e41d82a0854eaf6f0e2beb/SEEKABLE_ZSTD.md).

Verify independent decoding, content-size handling, seek-table integrity, Imager catalog metadata and write/verify for the supported Imager versions and platforms. Upstream notes multi-frame support, so qualify client versions and test the actual seekable artifact and trailing table. Use separately authorized disposable Pi 4 and Pi 5 acceptance media to test partition layout, boot, expansion, expected hardware settings and offline startup. Turn off the opt-in or keep it for internal inspection if compatibility or the measured trade-off is unacceptable. [Imager release history](https://github.com/raspberrypi/rpi-imager/releases).

## Delivery order and release gates

1. Establish the baseline and pass boundaries. Then evaluate streaming output hashing and XZ extraction separately with ordinary framing and unchanged cache formats.
2. Evaluate cache verify-and-copy, optional sharing and decoded cache in that order. Profile PIMOD in parallel with those measurements. Test COW after the exact-length output path is established. Evaluate seed recovery and OCI read costs independently.
3. Combine only accepted changes and repeat the normal matrix with cold and warm caches. Keep fresh and forked runs distinct and check older frozen runs continue to validate and build using their own recipe. Roll back through the prior trusted recipe or feature setting for new runs. Drain and reconcile worker, lock and temporary state first. Keep prior candidates, sidecars and manifests available.
4. For implementation review, run the canonical builder shell and Python suites listed in [CI](../.github/workflows/pib-image-builder.yml). Extend relevant fixtures for stream failure, cache corruption and locking, candidate resume, publication, and cleanup. If adapting the SD reference, run its disposable pipeline and snapshot fixtures. Verify the manifest and LAN-serving path in an isolated environment, then record hardware acceptance separately before any distribution policy changes. [SD pipeline checks](https://github.com/pib-rocks/image-pipeline/blob/6a30a1b0ee117bbb68e41d82a0854eaf6f0e2beb/DEVELOPMENT.md).

## Source revisions

Source inspected at builder `174274f654689e5e9090b78b87a6a953533f4920` and SD pipeline `6a30a1b0ee117bbb68e41d82a0854eaf6f0e2beb`. Both local clones were indexed and searched with JCodeMunch, with source checks against the working trees. DeepWiki index dates and source revisions could not be verified on 2026-12-24. The baseline uses the checked-out source.

## Observed PIMOD build durations, 2026-12-24

The following successful Actions runs provide a preliminary range for
`pimod_build`. Durations were calculated from the first stage heartbeat
(timestamp minus elapsed seconds) and the stage end timestamp. Repeated log
lines were counted once.

| Date | Variant | PIMOD duration | Actions run |
| --- | --- | ---: | --- |
| 2026-12-24 | pib5edu | 13 min 50 s | [51591396660](https://github.com/johnd0e/pib-image-builder/actions/runs/51591396660) |
| 2026-12-23 | pib5edu | 14 min 58 s | [51406746719](https://github.com/johnd0e/pib-image-builder/actions/runs/51406746719) |
| 2026-12-23 | pib5edu | 11 min 39 s | [51340964992](https://github.com/johnd0e/pib-image-builder/actions/runs/51340964992) |
| 2026-12-23 | pib4edu | 17 min 16 s | [51306610420](https://github.com/johnd0e/pib-image-builder/actions/runs/51306610420) |
| 2026-12-22 | pib5edu | 14 min 06 s | [51086037481](https://github.com/johnd0e/pib-image-builder/actions/runs/51086037481) |
| 2026-12-22 | pib5advanced | 11 min 06 s | [51077772400](https://github.com/johnd0e/pib-image-builder/actions/runs/51077772400) |

The mean is approximately 13 min 49 s, with a range of 11 min 06 s to
17 min 16 s. These runs differ in variant and conditions, so the figures
are not a controlled comparison. They support profiling PIMOD's internal
steps before selecting an optimization. They do not measure those steps
individually.

## Synthetic experiment results, 2026-12-24

The [v0.7.24 pib5edu run](https://github.com/johnd0e/pib-image-builder/actions/runs/51591396660)
provided one normal build trace. Its matrix log recorded 830 s in
`pimod_build`, 135 s in `pishrink_in_place` and 118 s in `zstd_compress`.
These are individual stage durations from one run. They do not establish a
baseline distribution or the cost of individual PIMOD substeps.

Two local scratch scripts exercised synthetic 128 MiB inputs in three
alternating baseline/stream rounds. The WSL run used /tmp tmpfs on x86_64.
The ARM64 run used /dev/shm on the worker, with nice 15 and a 120-second
timeout per script. Temporary directories were removed after each run.
The compression test used zstd level 3 with two threads and a stream size
hint. The XZ test used two decoder threads. The cache test used the actual
cache get operation and a private single-pass copy/hash prototype under
the same cache lock.

| Platform | Operation | Baseline seconds | Stream seconds | Median change |
| --- | --- | --- | --- | --- |
| WSL x86_64 | zstd and hashes | 0.258, 0.236, 0.249 | 0.250, 0.296, 0.248 | +0.4% |
| ARM64 | zstd and hashes | 0.482, 0.534, 0.491 | 0.668, 0.583, 0.549 | +18.7% |
| WSL x86_64 | XZ and hash | 0.449, 0.442, 0.441 | 0.496, 0.458, 0.470 | +6.3% |
| ARM64 | XZ and hash | 0.902, 0.901, 0.907 | 0.807, 0.808, 0.810 | -10.4% |
| WSL x86_64 | cache copy and hash | 0.213, 0.207, 0.225 | 0.236, 0.200, 0.186 | -6.1% |
| ARM64 | cache copy and hash | 0.157, 0.162, 0.162 | 0.141, 0.143, 0.143 | -11.7% |

Both platforms preserved the decoded SHA-256. The compressed output differed
by three bytes in size. Truncated XZ was rejected. Cache checks confirmed
busy entries and locked partials were retained, stale unlocked partials
were removed, and corrupt content did not replace the destination.

These are memory-backed microbenchmarks with synthetic data, no fsync and
no physical I/O accounting. They do not measure NVMe savings, production
thread settings, real image compressibility or full build time. Keep the
current recipe unchanged. Prioritize a representative isolated ARM64 test of
XZ and cache materialization, followed by paired storage measurements on a
disposable filesystem. The zstd prototype needs further profiling before
adoption. Full contention, storage-pressure and boot acceptance remain open.

Scratch scripts are in the local ignored `.scratch/` directory.
## Follow-up: compression and hash pipelines

The builder records both the compressed artifact SHA-256 and the extracted
raw image SHA-256 in the manifest. The current path compresses the raw file,
then separately reads each file for its digest. Hashing both streams during
compression could avoid those two producer-side reads. Independent
verification at publication and other trust boundaries still applies.

A follow-up compared file compression plus two hashes with Python stream
filters and native tee/sha256sum streams. Each used the same synthetic
256 MiB input, zstd level 3 and two compression threads. Three rounds
alternated execution order. All compressed and extracted digests passed
independent verification. The stream frame was three bytes larger.

| Environment | File baseline seconds | Python stream seconds | Native stream seconds |
| --- | --- | --- | --- |
| WSL tmpfs | 0.593, 0.403, 0.451 | 0.510, 0.463, 0.557 | 0.333, 0.299, 0.315 |
| ARM64 tmpfs | 0.977, 0.969, 0.977 | 1.208, 1.075, 1.068 | 1.178, 1.154, 1.140 |
| ARM64 NVMe temporary files | 1.368, 1.387, 1.417 | 1.413, 1.383, 1.635 | 1.466, 1.447, 1.444 |

The ARM64 NVMe test used a unique temporary directory on the verified root
filesystem, low CPU and I/O priority, a 240-second timeout and no active
build units at start. The test synchronized output and advised eviction of
the input file before each timed round. The kernel may retain cached pages.
No global cache settings were changed. Temporary files were removed.

The native stream median was about 4.3% slower than the file baseline on
ARM64 NVMe. The Python stream median was about 1.9% slower. These small,
synthetic trials do not establish production savings. Keep the existing
compression path until a representative image and physical I/O measurements
show a benefit. The native pipeline also needs explicit failure and
publication handling before any production use.

The local scratch script is `.scratch/builder-zstd-hash-followup.py`.
Its default mode uses the system temporary directory. The opt-in
`PIB_LAB_DISK=1` mode also synchronizes files and advises input eviction.
Run disk experiments only after checking host identity, free space and
active workers.
## Revised benchmark plan: real image sizes

The 128 MiB and 256 MiB experiments above establish functional behavior and
small-buffer overhead only. Their timing results cannot determine whether
streaming helps real builds. In particular, tmpfs results and the short NVMe
trial do not establish physical read savings. Treat the earlier performance
recommendations as provisional until the large-file measurements pass.

The v0.7.24 pib5edu manifest records 15,556,772,352 raw bytes and
7,653,909,318 compressed bytes. On 2026-12-24 the ARM64 worker reported
8,449,638,400 bytes of RAM, approximately 7,548,403,712 available, and
230,073,397,248 bytes of available root-filesystem space. The raw image
exceeds total RAM. The compressed artifact also competes with the OS,
other processes and the raw image for page cache. Recheck all values before
any experiment.

### Proposed procedure

1. Prefer a disposable ARM64 host with matching NVMe, ext4 and memory.
   Record host identity, RAM, swap, filesystem, free space, CPU, zstd/xz
   versions, thread settings, thermal state and concurrent load. Use a
   dedicated experiment directory and cache namespace. On the shared worker,
   schedule a quiet window and obtain authorization for the I/O load.
   Abort if a build starts, identity differs or reserved headroom is threatened.
2. Use a retained, verified image and its manifest as the source. Copy or
   decode into the experiment directory, verify its full raw and compressed
   identities, and keep the original untouched. Budget space for the raw
   input, compressed source, one output and safety margin. At these sizes
   the first three alone need about 28.7 GiB. Set a hard experiment budget
   and preserve the configured production free-space reserve. Reuse output
   slots sequentially within the experiment directory.
3. Compare the current file compression plus separate raw and compressed
   hashes against streaming both hashes. Start with production zstd settings
   and identical input, then vary threads only as a separate experiment.
   Include output synchronization and equivalent integrity work in both
   timed paths. Verify decoded size and SHA-256 independently outside the
   timed section. Keep publication checks unchanged.
4. Run at least three alternating pairs in each cache condition. For cold-ish
   reads, sync private files and use per-file POSIX_FADV_DONTNEED where
   supported. Record that eviction is advisory. Never drop global page
   caches on the shared host. For warm repeats, measure actual read bytes
   and available memory; a full raw image cannot be warm in RAM. Report
   persistent cache state separately from page-cache state.
5. Collect elapsed and CPU time, peak memory, swap, temperature/throttling,
   process read/write bytes and backing-device counters where available.
   Record background I/O and writeback. Report medians, ranges and paired
   differences. Distinguish logical reads from physical reads. Stop if
   results are contaminated by production activity.
6. Apply the same size-aware method to XZ extraction and cache copy/hash.
   Use actual pinned archives and cache objects, including cold and warm
   hits, partials and corruption fixtures in the isolated namespace.
   Measure one change at a time. Test failures on disposable storage only.
   Adopt changes only after integrity checks and the gates in section 1 pass.

No production recipe change or large-file experiment was performed as part
of this plan revision.
## Full-size ARM64 experiments, 2026-12-24

The authorized runs used private temporary files on the worker's ext4 NVMe
filesystem. The original published image and cache objects were read only.
The launcher used low CPU/I/O priority, checked for active build units and
reserved 100 GiB of free space. It aborted on a detected active worker or
low space. Both experiment directories were removed and free space returned
to the pre-test value. No production recipe or publication state changed.

### Compression and both hashes

The v0.7.24 pib5edu image contained 15,556,772,352 raw bytes and
7,653,909,318 compressed bytes. The baseline used `zstd -T0 -3` followed
by separate file hashes. The native prototype used `tee` and
`sha256sum` on both streams with explicit child waits. Each round included
output synchronization. The private raw input was synchronized and
POSIX_FADV_DONTNEED was requested before each run. Three pairs alternated
execution order.

| Pair | Baseline seconds | Stream seconds | Baseline read bytes | Stream read bytes |
| --- | ---: | ---: | ---: | ---: |
| 1 | 190.353 | 145.924 | 38,765,318,144 | 15,556,775,936 |
| 2 | 190.533 | 150.639 | 38,766,612,480 | 15,556,775,936 |
| 3 | 202.357 | 147.843 | 38,767,464,448 | 15,556,775,936 |

The median elapsed time fell from 190.533 s to 147.843 s, about 22.4%.
Process-attributed physical reads fell about 59.9%. Median CPU time rose
from 397.763 s to 474.833 s, about 19.4%. Output size and SHA-256 matched
the published artifact in all six rounds. Each output independently decoded
to the expected raw size and SHA-256.

The full-size result supersedes the small-buffer performance interpretation.
It justifies a guarded implementation trial. Preserve atomic publication,
all pipeline exit statuses, exact lengths, frame compatibility and the
independent downstream checks before considering deployment.

### XZ extraction and cache materialization

The actual pinned base archive was 1,186,986,032 bytes and extracted to
5,821,693,952 bytes. The baseline used `xz -T0 -dc` and a separate raw
hash. The stream used `tee` and `sha256sum` while decoding. Output was
synchronized. Each output independently matched the official raw identity.

| Pair | XZ baseline seconds | XZ stream seconds | Cache baseline seconds | Cache stream seconds |
| --- | ---: | ---: | ---: | ---: |
| 1 | 38.168 | 25.640 | 6.424 | 6.064 |
| 2 | 35.136 | 31.827 | 6.318 | 6.034 |
| 3 | 40.681 | 42.546 | 11.840 | 10.547 |

XZ median elapsed time fell from 38.168 s to 31.827 s, about 16.6%.
The third pair regressed, so repeat under representative load before
adoption. Stream process-attributed reads were about 1.187 GB per round,
versus 4.40–5.13 GB for the baseline. CPU time was similar.

The cache trial used the actual archive as a private cache object.
The median changed from 6.424 s to 6.064 s, about 5.6%. Both methods
recorded about 1.187 GB of physical reads per round. The timing varied
substantially and a larger benefit is unproven.

### Limits and next decision

The kernel's per-file eviction request is advisory. Process I/O counters
include waited-for children and device counters include other host activity.
The raw image exceeds RAM; the base archive and extracted base are smaller.
These trials covered advisory eviction and repeated alternating runs.
Separate warm-state trials, thermal monitoring and full per-stage memory
sampling remain outstanding. No global cache settings were changed.
The real build's end-to-end benefit remains unmeasured.

Prioritize a guarded zstd prototype and a representative XZ repeat.
Validate failure handling, legacy frozen runs and the full automated suite
before any recipe rollout. Keep cache changes deferred pending stronger
paired evidence. The local scripts are
`.scratch/builder-fullsize-zstd.py` and
`.scratch/builder-fullsize-xz-cache.py`.
