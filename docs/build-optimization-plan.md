# PIB image build optimization plan

Use [experiment status](experiment-status.md) for open acceptance, [the complexity review](optimization-complexity-review.md) for deferred decisions and retained measurements, and [the optimization guide](build-optimizations.md) for supported behavior. Sections 1–8 and the delivery order describe the original plan. Dated results and later rollout decisions take precedence. Full-size ARM64 measurements supersede earlier synthetic trials; repeat them only for a specific change or new evidence.

> **Current COW acceptance, 2026-12-25:** The fresh ARM64 multivariant build passed. See the acceptance record at the end of this document. The default remains file-copy pending the separate enablement decision.

## Goal

Reduce preparation and build time, NVMe traffic, and peak disk use on the dedicated ARM64 builder. Preserve the frozen-run contract, image preflight, compressed and extracted image identity, and Raspberry Pi Imager compatibility. The changes and numeric gates below are proposals. The initial plan contained no measurements. See the synthetic experiment results below.

## Baseline behavior at plan creation (2026-12-24)

- The locked build runs PIMOD once per matrix to create a common seed. Its recipe starts from verified Raspberry Pi OS Desktop ARM64, sets the recipe directive `PUMP 40G`, installs the ARM64 environment and PIB payload in a chroot, then shrinks the seed in place with pinned PiShrink and checks it. Each non-seed variant uses `cp --reflink=auto --sparse=always`, mounts the copy to set the variant and embedded provenance, and passes its own preflight. Reflink depends on the backing filesystem. When sharing fails, the sparse copy still has to read and copy data. The seed has a 45 GiB headroom check and variants have a 30 GiB check. [Locked build](../recipe/pib-build-worker), [Pifile](../recipe/pib-image.Pifile), [variant helper](../recipe/pib-set-image-variant), [preflight](../recipe/pib-image-preflight).
- Every variant already uses `zstd -T0 -3`. The builder then reads the raw and compressed files separately to compute their SHA-256 values. Candidate resume is a metadata check. Release-manifest generation independently hashes compressed bytes from disk and uses recorded extracted identity, with a decode fallback for older manifests. Publication-access repair independently hashes the candidate when that action is invoked. These checks serve different stages. [Locked build](../recipe/pib-build-worker), [manifest generator](../scripts/create-release-manifest.py), [privileged wrapper](../recipe/pib-build-control).
- The content-addressed download cache already supports object locks, partial transfers, verification, eviction, and reuse of base OS archives and OCI blobs. Base acquisition materializes an archive, hashes it, extracts it with `xz -T0 -dc`, and compares extracted length and SHA-256 with official metadata. A miss without an official compressed digest first decodes the archive in the cache helper to establish the extracted identity. Forks already hard-link prepared input trees. [Base OS acquisition](../recipe/pib-acquire-base-os), [cache implementation](../recipe/pib_download_cache.py), [shared cache guide](portable-builder.md#shared-cache), [fork helper](../recipe/pib-fork-prepared-run).
- The SD conversion pipeline already uses a read-only loop origin, a device-mapper COW snapshot, and a checked PiShrink adapter. It streams the resulting byte range through raw SHA-256, compression, and compressed SHA-256 without materializing a second raw file. Ordinary Zstandard is the default. Seekable output and full archive readback are separate opt-ins. This is a reference implementation for the builder. The builder's variant stage starts from an already shrunk seed and does not need the SD pipeline's shrink adapter. [SD build and compression path](https://github.com/pib-rocks/image-pipeline/blob/6a30a1b0ee117bbb68e41d82a0854eaf6f0e2beb/wsl/build-pib-image.sh), [stream hash helper](https://github.com/pib-rocks/image-pipeline/blob/6a30a1b0ee117bbb68e41d82a0854eaf6f0e2beb/wsl/hash-image-stream.py), [seekable output guide](https://github.com/pib-rocks/image-pipeline/blob/6a30a1b0ee117bbb68e41d82a0854eaf6f0e2beb/SEEKABLE_ZSTD.md).

## 1. Measure the baseline on a dedicated ARM64 worker

1. Use the existing ARM64 builder during an agreed quiet window. Keep experiments in private, bounded directories on its NVMe filesystem. Record CPU count and affinity, memory and swap limits, cooling and throttling, kernel, storage and mount options, tool versions, worker revision, and enabled services. Keep storage headroom, service load and network conditions comparable. Record actual reflink capability with an explicit same-filesystem probe and record which copy path was used. Keep production locks, runs, downloads, devices and publication separate from the experiment.
2. Freeze the same OS metadata response and archive, application commits, OCI and asset identities, APT repository snapshot or fixture with identical signed indexes and package versions, recipe dependencies, profile, variant order, and tool pins. Use fresh run IDs with matching input digests. Use a single seed build, the normal Pi 4/Pi 5 education pair, and all variants, with a representative run for each Smart Chats profile. For clone, codec and recovery tests, start with the exact same preflighted raw seed or candidate. Compare separately built images by filesystem and provenance contracts where timestamps or ext4 journal bytes can differ.
3. Run paired baseline and treatment rounds in alternating order. Start with at least three pairs per relevant case and repeat when the difference approaches run-to-run variation. Distinguish cold persistent download, Docker, and package caches from a warm repeat, and distinguish page-cache state from both. Use disposable cache namespaces, equal initial cache snapshots and worker-local page-cache controls. Include warm persistent caches with cold page cache for disk-read tests. Test prepared-run build and retry separately from fresh preparation. Use a controlled mirror for measured download tests and report HTTP transfer time and bytes separately.
4. Record stage and end-to-end wall time, elapsed time excluding and including lock waits, process/cgroup user and system CPU time, peak RSS, swap and thermal throttling. Record worker I/O accounting and backing-device read/write bytes, throughput, queue depth, service time and I/O wait. Sample available space and allocated blocks for seed, variant, overlays, inputs and output, alongside logical file sizes and COW high-water marks. Capture compression and decode throughput, artifact sizes, APT/download metrics, fsck time and startup/cleanup duration. Use `STAGE_START`, `STAGE_END` and `PIB_IMAGE_RESOURCE_USAGE` where present. Add instrumentation as a separate patch and quantify its overhead before changing behavior. Include writeback completion and identical integrity work inside both timed paths.
5. Keep raw samples, medians, ranges and paired differences. As a starting gate, require at least 5% median end-to-end improvement in the affected lane, or at least 10% lower target-stage time or physical read/write bytes or peak allocation, with at most 5% end-to-end regression in the other tested cache state. Require the effect to exceed baseline variation. Section-specific gates below also apply. Review any threshold changes before the paired tests. [Runner operations](runner-operations.md).

## 2. Hash both streams during image compression

**Accepted for guarded implementation, P1.** Replace only the two producer-side rereads in the locked matrix. Feed the preflighted raw file, or later a mapper of known size, through a bounded counting SHA-256 filter into Zstandard. Hash and count the encoder output as it is written to a same-filesystem temporary candidate. Reuse the SD pipeline's filter design in a frozen builder-owned helper. Propagate every pipeline exit, confirm the expected input length and the output length on disk, and require successful close before emitting digests, sidecars and PASS evidence. Preserve the non-overwriting candidate contract and stage-specific errors. Benchmark `--stream-size` with the exact byte count where supported so the standard frame can retain its content-size field. Keep `-T0 -3` fixed initially. Stdin framing and filter overhead can change size or throughput. [Zstandard CLI reference](https://github.com/meta/zstd/blob/dev/programs/zstd.1.md).

Compare the current file encoder plus separate hashes with the filter pipeline against the same seed and non-seed image. Measure physical reads with cold pages, CPU and wall time with warm pages, compressed size and peak RAM. Outside the timed runs, independently reread the archive and decode it to compare both lengths and hashes against the manifest and original raw bytes. Cover truncation, short reads, killed processes, short writes and ENOSPC. Require identical extracted bytes, a standard artifact no more than 1% larger than baseline, no incomplete PASS, and passing Imager checks. Preserve independent downstream readbacks. Revert to file compression plus post-write hashes for new runs if framing, compatibility, failures or the performance gate regress.

## 3. Hash the base image during XZ extraction

**Accepted for guarded implementation, P1 after the stream helper.** In base acquisition, count and hash decoded bytes as they are written to the run's temporary image. Bound output by official extracted length. Preserve decoder completion, size, official hash and compression/download provenance checks before renaming the image and updating the lock. Preserve the official compressed hash check where available. When it is absent, continue to require the official extracted hash and size, recording the observed compressed digest. A later change may let the cache miss path validate and materialize the decoded image in one pass so it can commit the alias and run input after the same validation. Keep resumable partial download handling and per-object locking intact through this change. XZ already requests automatic threading. Actual parallel decoding depends on archive block layout and memory limits. [XZ manual](https://tukaani.org/xz/man/xz.1.html).

Compare current and streaming acquisition for both metadata cases on cache hits, misses and resumed downloads. Report decoder CPU and RSS and physical reads and writes. Reject truncated archives, wrong archive or decoded hashes, wrong sizes and outputs over the limit. Require the same lock and offline build behavior under eviction. Keep the existing cache-miss decode in both lanes. Follow the [accepted implementation sequence](#accepted-streaming-hash-implementation-sequence) for the enablement and rollback gates.

## 4. Avoid cache materialization copies where safe

**Priority P1 for verify-and-copy in one pass, P2 for sharing or a decoded cache.** The previous `Cache.get` path hashed then copied. The current generic hit path verifies while copying. The cache import path still checks the source, copies and checks the destination. First measure copy and digest work independently. Test one pass for hashing and writing a private temporary destination, with a verified length and atomic placement. Keep an independent check where a different consumer requires proof of bytes at rest. Next compare a verified reflink and an atomic same-filesystem promotion of an already verified private object. Use plain verified copies across filesystems and wherever ownership, filesystem support or isolation requires them. Evaluate caching decoded base images separately, keyed by official extracted SHA-256 and length. Include the extra storage, integrity reads and eviction costs in that comparison.

Keep every prepared run self-contained after cache eviction. Allow hard links only if all aliases and containing directories prevent unauthorized inode writes, including chmod/chown paths and already-open writable descriptors. Prefer reflinks or copies when independent ownership or write access is needed. Audit current fork aliases and consumers before extending that pattern. Never share a writable PIMOD target, variant raw, or candidate with the cache. Use validated descriptors, enforce regular-file and path boundaries and serialize verification, materialization, replacement and pruning using the existing lock order. Preserve object and alias validation and corruption recovery. [Cache implementation](../recipe/pib_download_cache.py), [fork helper](../recipe/pib-fork-prepared-run).

Compare baseline copies, single-pass copies and verified reflinks on the normal topology and on a cross-filesystem fallback. On warm repeats measure cache hit CPU, physical traffic, allocated blocks, transferred bytes and prune reclaim. Test corruption, concurrent prune/read, symlink substitution, mutation after materialization, partial writes and prepared-run reuse after eviction. Require no writable sharing across cache and run boundaries, same locked digests and meaningful net savings after counting retained decoded objects. Restore copies and existing cache schemas as the fallbacks.

## 5. Use device-mapper COW for non-seed variants when copying is costly

**Priority P2 after Sections 1 and 2.** Keep the seed immutable and attach it through a read-only loop. Create a per-variant COW backing file and exact-length mapper. Add a guarded internal image-source interface that supplies verified partition devices for a worker-owned file or mapper. Reuse the current variant edits and complete preflight, including filesystem checks, with explicit writable and read-only phases. Feed the mapper's exact seed byte length into the compression/hash pipeline after unmounting and flushing writes. Prototype this only after the shrink step. A single-variant build needs no overlay. Device-mapper snapshots can become invalid if their writable store fills. Sparse backing also requires physical space for changed chunks, metadata and concurrent output. [Linux device-mapper snapshot documentation](https://docs.kernel.org/admin-guide/device-mapper/snapshot.html).

Check kernel support, sector geometry, origin identity, capacity and COW status, including after mutation and before artifact promotion. Keep the current capacity gates until bounds are characterized. Use the existing privileged worker and serialization. Reject arbitrary device paths, record ownership and mapping identity per run, and clean up mount, partition mapping, mapper, then loop devices and overlay. Exercise INT/TERM and forced-stop recovery. If teardown fails, preserve identifiable state for guarded recovery. Permit fallback to the file-copy lane before variant writes begin. Recover a partially mutated or invalid snapshot explicitly.

Compare verified reflink, sparse-copy fallback and COW on the same seed and representative variants. Measure clone/setup time, writes, allocated and changed blocks, compression read throughput and cleanup. Force small-COW overflow, full backing storage, cleanup failure and missing kernel support; verify the source digest and absence of stale resources after recovery. Compare partition geometry, embedded variant and provenance, read-only preflight, and offline first-boot results. Require clear savings on the deployment filesystem, with the verified-reflink result as the reference where available. Otherwise retain `cp --reflink=auto --sparse=always` and the existing guardrails.

Follow the [agreed implementation and enablement sequence](#agreed-cow-implementation-and-enablement-sequence).

## 6. Profile PIMOD, package setup and the I/O-heavy steps

**Priority P1 for profiling, P2 for measured changes.** Time PIMOD base copy/growth, mounts, APT operations, app setup, payload and OCI installs, finalization and PiShrink separately using the pinned worker and existing APT diagnostics. The Pifile has a bootstrap APT update/install sequence. The OS helper updates again, installs another package group, then introduces the PIB repository before another update/install. ROS and Python setup also run within the seed build. Attribute network, dpkg unpack/triggers, application setup, zeroing and writeback costs before choosing a change. [APT diagnostics](../recipe/pib-apt-diagnostics), [OS packages](../recipe/pib-os-packages), [app setup](../recipe/pib-build-apps).

- If repeated downloads dominate, test a worker-local mirror or verified package download cache with the same signed indexes, package versions, architecture and repositories. If repeated index refresh dominates, test combining only steps that use the same sources and need no intervening refresh. Keep repository changes, apt sandbox permissions, signature checks and failure reporting intact. Review installed package and Python inventories, service enablement, source and key hashes, and existing installer parity before adoption. A reusable prepared base layer is a later option only if its cache key covers the OS digest, pinned recipes, dependency snapshots and tool versions, and the layer excludes per-run credentials and state.
- If host I/O dominates, isolate copy/growth, embedded OCI archive copying, PiShrink checks and zeroing, and per-variant global `sync`. Compare a scoped filesystem flush only if the resulting write and unmount ordering has equivalent durability. Measure any smaller seed growth or sparse-copy change against the complete seed workload and a worst-case space fixture. Preserve filesystem integrity, first-boot expansion, offline startup, cleanup and shrink semantics.
- Compare unmodified and one-change builds with identical signed package inputs in cold and warm cache conditions. Measure per-step time, package requests, CPU and device bytes, then compare full wall time and peak allocation. If inventories or filesystems differ unexpectedly, worker failures increase, or the gain stays within noise, keep the existing PIMOD/apt sequence and capacity gates. [Installer parity](installer-parity.md), [host setup](host-setup.md).

## 7. Reduce repeated archive and recovery I/O

Seed recovery correctness is a separate task if this path is revisited.
The current worker decodes to the final raw path and may leave a partial
file on failure. Decode to a temporary file, verify length and digest and
promote atomically before use. Sparse decoding remains an optional
performance experiment.

**Priority P2 for seed recovery, P3 for archive and validation changes.**

- Current seed recovery decodes a candidate to a regular raw file after checking candidate metadata. Evaluate sparse decode into a temporary file with explicit decode exit, exact extracted length and hash checked against the candidate manifest. Preserve preflight and require strong evidence at the point where a recovered seed feeds another variant. Compare current and sparse recovery for the same candidate, including corrupted archives, short writes and interruption. Require identical raw digest, hole-sensitive allocation savings and safe retry. Fall back to the existing file-based recovery with equivalent validation when sparse output is unavailable. [Seed recovery](../recipe/pib-build-worker).
- Preparation exports OCI images with `docker save`, inspects the archive and hashes it. The tar is copied into the image and read by variant preflight and offline first-boot Docker import. The payload is already streamed from a normalized tar into Zstandard, but its archive is hashed again. Measure these costs and distinguish verification from data movement. First trial in-flight hashing when writing new tar or payload artifacts, preserving independent checks and tar validation from disk. Consider a different OCI archive representation only as a separate contract change with required list, tag, digest, manifest, and offline load checks, including first-boot retry and deletion after successful import. Undo archive changes if Docker load, target boot time, existing prepared runs or end-to-end metrics regress. [OCI acquisition](../recipe/pib-acquire-containers), [payload preparation](../recipe/pib-prepare-payload), [image preflight](../recipe/pib-image-preflight), [first boot](../recipe/pib-first-boot).
- Count full-file validation reads at preparation, privileged build admission, frozen worker startup and publication, separating the routine path from optional repair and legacy decode. Merge work only within the same trust boundary on the same protected bytes. A cross-stage handoff needs immutable, trusted storage and an explicit threat and corruption review. Require fresh content verification or equivalent protected-storage evidence at each retained trust boundary. Prefer retaining independent checks until measured cost justifies a verified design. Compare identical normal and interrupted runs; require rejection of changed, truncated, swapped or stale artifacts and preserve Imager's two hash and size pairs. [Locked input validation](../recipe/pib-validate-build-lock), [manifest generator](../scripts/create-release-manifest.py).

## 8. Evaluate codec tuning and optional seekable output

**Priority P3 after the ordinary stream path is stable.** Treat seekability as a way to reduce random-access inspection time. Keep ordinary output as the baseline. Compare `zstd -T0 -3` against explicit thread counts only if CPU scaling, memory pressure or thermals warrant it. Test other levels separately with an agreed size ceiling. If inspection time is worth measuring, compare the ordinary stream with opt-in `t2sz` at level 3 and the SD pipeline's 8 MiB frame size. Record encoder version, frame settings, compression time and size, sequential decode throughput, and cold/warm random-read time with the inspection reader. Propose a separate opt-in gate of at least twice the cold random-read throughput on the inspection workload, at most 5% larger artifacts and at most 5% slower sequential decode. Set the inspection workload and limits before measuring. The SD pipeline's check uses optional `zstd -t`. Benchmark full decoded-length and digest comparison as its own validation cost, preserving existing required gates for every option. [SD pipeline seekable guide](https://github.com/pib-rocks/image-pipeline/blob/6a30a1b0ee117bbb68e41d82a0854eaf6f0e2beb/SEEKABLE_ZSTD.md).

Verify independent decoding, content-size handling, seek-table integrity, Imager catalog metadata and write/verify for the supported Imager versions and platforms. Upstream notes multi-frame support, so qualify client versions and test the actual seekable artifact and trailing table. Use separately authorized disposable Pi 4 and Pi 5 acceptance media to test partition layout, boot, expansion, expected hardware settings and offline startup. Turn off the opt-in or keep it for internal inspection if compatibility or the measured trade-off is unacceptable. [Imager release history](https://github.com/raspberrypi/rpi-imager/releases).

## Original delivery order and release gates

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

1. Use the existing ARM64 host with isolated, bounded experiment files.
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
   Measure one change at a time. Test failures only on private, size-limited storage.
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

The subsequent operator decision accepts guarded implementation of streaming
Zstandard hashing and XZ extraction hashing. Keep both opt-in until their
focused correctness and performance gates pass. Repeat representative XZ
measurements because one full-size pair regressed. Validate failure handling,
legacy frozen runs and the applicable automated suite before rollout.
Keep cache materialization changes deferred pending stronger paired evidence.
The local scripts are
`.scratch/builder-fullsize-zstd.py` and
`.scratch/builder-fullsize-xz-cache.py`.

### Device-mapper COW feasibility on ARM64, 2026-12-24

A privileged, isolated test ran on the worker's ext4 NVMe filesystem
(/dev/nvme0n1p2). It used a private 5,821,693,952-byte Base OS image
verified against the official raw SHA-256. The source archive was read only.
The test applied 8,192 deterministic, scattered 4 KiB writes to each private
variant and compared SHA-256 over the full resulting byte range.

| Lane | Setup | Writes + fsync | Full SHA-256 read | Allocated bytes |
| --- | ---: | ---: | ---: | ---: |
| Sparse copy | 28.548 s | 0.113 s | 14.625 s | 4,506,251,264 |
| Device-mapper snapshot | 0.034 s | 2.967 s | 12.537 s | 133,660,672 |

The filesystem rejected `cp --reflink=always`. The two resulting digests
matched, the private origin digest remained unchanged, and the snapshot
was removed in 0.023 s. A deliberately undersized 8 MiB store reported
`Invalid`. The main 128 MiB store approached capacity
(`261056/262144` sectors reported), so its size is unsuitable as a default.

This was one round with uncontrolled page-cache state and synthetic
block writes to a Base OS image. It did not exercise actual variant edits,
partition preflight, compression, first boot, interruption recovery or
a production-size shrunk seed. Physical I/O and peak storage were not
sampled. The full SHA-256 read is a read-throughput proxy only. Temporary
files and the test's own loop and mapper devices were removed. The working
recipe and published images were unchanged.

The result supports a guarded prototype on a representative shrunk seed.
Measure real filesystem edits, COW high-water marks and compression,
exercise overflow and recovery, and verify preflight before adopting it.

### Real variant COW prototype on ARM64, 2026-12-24

The isolated COW prototype ran on the worker's ext4 NVMe filesystem. It verified and privately decoded
the published v0.7.24 pib5edu image (15,556,772,352 bytes). The published
run allowed only pib5edu, so the prototype extended the lock and updated its
checksum and provenance in the private seed fixture to allow pib4edu.
Published inputs and the original lock were untouched.

It compared the existing file-copy setter with the same variant and
provenance edits on a device-mapper snapshot. Both outputs passed the
trusted recipe's file-based preflight. The snapshot was materialized only
for that independent preflight. The original private seed digest remained
unchanged and the owned mounts, mappings and loops were removed.

| Operation | File copy | Device-mapper COW |
| --- | ---: | ---: |
| Setup | 64.437 s | 0.035 s |
| Variant edit | 0.211 s | 0.103 s |
| Allocated bytes | 13,767,491,584 | 94,208 |

The snapshot's full-range SHA-256 read took 32.716 s. The snapshot setup
measurement excludes creation of the root partition mapping. File-copy
editing used the existing setter, while the prototype used a scoped sync
of the mounted filesystem. This was one run with uncontrolled page cache.
The copy and COW allocation figures exclude the shared seed, filesystem
metadata outside the files and compression output.

This result supports further guarded implementation work on ext4. It does
not establish end-to-end speed, physical I/O, compression throughput,
first-boot behavior, capacity bounds or interruption recovery. Use the
implementation and enablement sequence below for the rollout. Repeated
paired runs are needed to quantify performance.

The prototype requires ARM64 root in a private mount namespace, a matching
installed root-owned recipe snapshot, the existing publication state and
at least 100 GiB free. It creates private temporary files and maps only its
own loops. It is an operator-run experiment and is not part of the production
build workflow.

### Agreed COW implementation and enablement sequence

The real variant prototype supports implementing the guarded path. On ext4
it reduced setup from 64.437 s to 0.035 s and reduced variant file allocation
from 13,767,491,584 bytes to 94,208 bytes. The snapshot setup timing excludes
partition mapping. The prototype materialized the snapshot for file-based
preflight, and it did not measure direct compression, first boot or
interruption recovery. Use the measurements to justify implementation.
Keep repeated paired performance measurements separate from the single
controlled build required for enablement.

1. Add the device-mapper path behind an internal opt-in for non-seed
   variants. Keep the shrunk, preflighted seed on a read-only loop and put
   all variant writes into a private, worker-owned COW store. Create an
   exact-length mapper and guarded partition mappings under the existing
   privileged worker and serialization. Validate the registered origin,
   geometry, capacity and mapper status. Preserve existing free-space
   gates and keep `cp --reflink=auto --sparse=always` as the default until
   the enablement gate passes. Keep it as the fallback when the host
   cannot safely create an eligible snapshot before edits begin.
2. Run the existing variant and provenance changes against the owned
   device, flush and unmount the writable filesystem, then run complete
   device-aware preflight against the same snapshot with read-only mounts.
   Stream the mapper's exact seed byte range directly into Zstandard and
   the raw and compressed hash checks. Check snapshot health after edits,
   during final validation and before promoting the candidate. Keep the
   current archive, manifest, and lock contracts. A failed or invalid
   snapshot must stop the attempt and leave no eligible candidate.
   Recover or discard the owned snapshot before retrying from the seed.
3. Pass the applicable canonical checks and isolated COW tests before a
   real build. Compare variant, embedded provenance, filesystems,
   partition geometry, exact output length and decoded hash with the
   file-copy lane where the expected bytes are deterministic. Verify the
   seed digest independently. Exercise an undersized COW store, backing
   filesystem exhaustion, missing kernel support, interruption during
   edit and compression, and failed teardown. Check that failed attempts
   cannot promote an artifact and that normal cleanup removes only
   worker-owned mounts, partition mappings, mapper, loops and COW files
   in dependency order. For recoverable teardown failures, preserve
   owned state and verify guarded recovery after the worker stops.
4. Use the single existing ARM64 builder carefully. The isolated non-seed
   worker and failure fixtures have passed. For a fresh multivariant
   acceptance, schedule an explicitly authorized run in a quiet window,
   using a fresh run ID and the existing deployment filesystem. Confirm
   no active build, sufficient reserved space and a working file-copy
   fallback. Scope the opt-in to the frozen test recipe and keep its
   candidates unpublished. Do not alter the default recipe, live services,
   global caches or existing runs. Verify seed and non-seed preflight,
   manifest hashes, seed identity and resource cleanup. Record timings and
   peak COW use. Stop if the host becomes busy or headroom is threatened.
5. Enable COW for eligible non-seed variants only after that build passes.
   Keep the file-copy lane and document how to return to it without
   changing prepared-run inputs. Leave COW disabled if the checks or
   controlled build fail. Keep the existing hardware first-boot and
   distribution gates for any resulting image release.

### Future option: compress directly to storage

Consider streaming a preflighted raw image or COW snapshot through Zstandard
to storage without retaining a local compressed artifact. This is a separate
future optimization. The current local artifact and publication contracts
remain the default.

Evaluate transfer backpressure, interrupted uploads, retries, remote staging
and atomic promotion. Count and hash both streams, verify the stored size and
digest, and publish the manifest only after storage confirms completion.
Retain the seed and any required snapshot until acknowledgement. Define how
to recover a variant after a failed transfer and how Imager obtains the
published artifact. Removing the local compressed candidate changes the
current seed-recovery and offline-publication contracts.

### Future option: request another variant after a successful build

The current worker removes its common raw seed after a successful matrix.
A later request cannot attach a COW snapshot to that deleted file. The
existing recovery path can decode a verified seed candidate for the selected
seed variant when it remains available. A request for only a different
variant selects that variant as the seed, so it does not automatically
reuse the earlier candidate.

Evaluate an explicit reuse path for a compatible, retained or reconstructed
seed. Verify the source artifact and frozen lock, confirm that the requested
variant is allowed, and check recipe, profile and input identities before
reuse. A single-variant lock cannot authorize another variant. Define a new
prepared run and provenance contract when the variant set changes. Keep
source artifacts immutable and use a read-only origin for any COW snapshot.

Compare retaining a raw seed with reconstructing it from a verified artifact
on demand. Account for disk headroom, retention and eviction, concurrent
readers, decompression time and COW capacity. Use a fresh build when no
compatible source remains. Include this decision in the design for direct
streaming, which may remove the local compressed recovery source.

#### Potential implementation costs and decision criteria

The ARM64 prototype decoded a 15,556,772,352-byte published image into a
private raw seed in 57.1 s, including output flush. This excludes the
subsequent full raw identity check. The snapshot setup took 0.035 s, excluding
partition mapping, and the variant edit took 0.103 s. A full snapshot SHA-256
read took 32.716 s. These are single-run observations with uncontrolled
page-cache state. Compression and upload were not measured.

Keeping a raw seed indefinitely costs its allocated blocks for the entire
retention period. Reconstructing it on demand incurs a full decode, a
verification pass, temporary raw storage, COW allocation and output space.
Actual allocation depends on sparse handling and filesystem behavior.
If only the remote artifact remains, include download time, bandwidth and
temporary storage. Measure peak usage while the seed, COW and output coexist.

Prefer evaluating on-demand reconstruction for infrequent requests. Reuse
requires a verified source artifact, compatible pinned inputs and a new
prepared-run provenance contract when the requested variant was absent from
the original lock. Do not edit the original lock or published artifact.
Reject incompatible sources and fall back to a fresh build. Define retention,
concurrent-reader locking, expiry and cleanup before enabling reuse.

Compare this path with a fresh PIMOD build and with retaining a raw seed
for a bounded period. Include direct-streaming recovery costs if that
separate future option is adopted. This remains a potential feature for
later evaluation. No implementation or rollout is approved by this note.

### Accepted streaming hash implementation sequence

Implement Zstandard producer-side hashes first, then reuse the bounded
counting and hashing code for Base OS XZ extraction. Both changes are
accepted for guarded implementation and focused validation. Keep them
independently opt-in until their own enablement gates pass.

1. **Add the frozen stream helper and wire Zstandard first.** Add a
   recipe-owned helper such as `recipe/pib_hash_image_stream.py` and include
   it in recipe staging and the root-owned recipe snapshot. Give it a
   binary stdin-to-stdout interface, an optional expected byte count and a
   private result path for the final count and SHA-256. Where a length is
   supplied, reject excess before forwarding a chunk and reject short
   input at EOF. Write result metadata only after a successful output
   flush. Treat it as provisional until the caller has confirmed all
   producer, filter, encoder and writer exits and closed the output. Use the
   helper shipped with the selected recipe in both privilege contexts.

2. **Replace the producer rereads in the locked matrix.** In
   `recipe/pib-build-worker`, start after the existing seed or
   variant preflight. Pass the known raw file byte count through the first
   filter, then `zstd -T0 -3`, then the compressed output filter into a
   privately created same-filesystem temporary candidate. Qualify
   `--stream-size` with that exact count where supported. Require a
   nonempty compressed output and confirm the counted size against the
   file on disk. Check all stages before promotion, using explicit child
   waits for any processes outside the primary pipeline. Keep existing
   artifact names, owner and mode, manifest fields, checksum sidecars and
   candidate resume behavior. Publish PASS only after the candidate and
   its required evidence are complete. Preserve existing candidates on
   collisions and ensure signal or write failure cannot create a usable
   partial candidate. Preserve independent release-manifest and
   publication-access readbacks. The initial lane takes regular raw files,
   with the exact-count interface reusable by the separately gated COW
   path later.

3. **Prove the Zstandard path before proceeding to XZ.** Exercise the
   helper and the locked compression boundary with small fixed fixtures
   for seed and non-seed images. Independently hash/archive-stat the
   candidate and decode it to compare both byte counts, both digests and
   the complete raw identity with the original fixture and manifest. Test
   standard frame metadata and supported Imager clients on disposable
   media. Inject short/long input, compressor and filter failure, broken
   pipes, short writes, ENOSPC, INT/TERM and candidate collisions. Verify
   no PASS or overwrite and cover restart with a complete candidate and
   a candidate interrupted before its evidence committed. Run
   `tests/test-portable-builder.py`, `tests/test-ci-build-resume.sh`,
   `tests/test-release-manifest.sh`, `tests/test-publication-access.sh`,
   `tests/test-failed-raw-cleanup.sh` and
   `tests/test-recipe-source-completeness.sh` with the applicable
   canonical suite. On representative ARM64 seed and variant files, pair
   the current compressor and separate hashes with the integrated path
   under cold and warm pages and comparable writeback. Apply Section 1's
   performance gate and Section 2's maximum 1% archive-size increase,
   with matching decoded bytes and passing compatibility checks. The
   22.4% elapsed and 59.9% read reductions from the full-size prototype
   came with 19.4% higher CPU. Measure the actual helper before enabling
   it and include CPU and peak RSS.

4. **Wire Base OS extraction to the same helper.** In
   `recipe/pib-acquire-base-os`, retain the current download/cache branch,
   and replace only the post-extraction raw-file hash read in the guarded
   lane. Pass `xz -T0 -dc` through the helper with the official raw byte
   count into an attempt-owned same-directory temporary raw file. Reject
   any chunk before writing it if it would exceed the official raw size.
   Require decoder success through EOF, a successfully closed file, the
   exact raw size and official SHA-256 before atomic promotion or
   manifest and lock advancement. Preserve a previous valid destination
   and clean up output from the failed attempt. Retain the official
   compressed digest check where supplied and keep the accepted cache-hit
   historical provenance policy for catalogs that supply only the raw
   digest. Keep live catalog resolution, compressed size checks, download
   locking and partial recovery under the
   [shared-cache plan](portable-builder-and-shared-cache-plan.md).
   Leave the existing cache-miss validation decode in
   `recipe/pib_download_cache.py`; combining it with final extraction is
   future work.

5. **Prove Base OS identity and recovery.** Extend the acquisition
   fixtures in `tests/test-portable-builder.py` to exercise the actual
   recipe with and without an official compressed digest. Cover hit,
   miss and resumed download, short and oversized decoded output, bad
   XZ checksum or truncation, valid wrong archive, raw and official
   compressed digest mismatches, interruption and write failure.
   Independently hash and measure the final raw fixture, assert the
   temporary output never grows beyond the bound, and check that failure
   does not advance the manifest or lock. Exercise a frozen run and a
   compatible fork after cache eviction. Repeat the paired full-size XZ
   stage comparison under representative load and cold/warm pages, with
   identical archive and cache behavior within each pair. The earlier
   median improved 16.6% and one pair regressed. Record the eliminated
   raw-image reread, elapsed time, CPU, RSS and physical I/O. Apply
   Section 1's performance gate independently of Zstandard and keep the
   separate raw hash path available if the gain is within variation or
   any correctness or recovery gate fails.

6. **Enable or roll back each path independently.** Run the relevant
   [canonical checks](portable-builder-validation.md) and record the
   revision, exact commands, results and measurement limits. Enable each
   guarded lane for newly prepared runs only after its correctness,
   compatibility and performance gates pass. Keep the existing file
   compression plus separate hashes and XZ extraction plus separate raw
   hash as selectable new-run fallbacks. Bind the selected code to the
   staged and trusted recipe through the existing freeze path. Keep
   installed snapshots and inputs needed by older prepared runs and
   verify their existing validators, legacy manifests and candidates
   without rewriting them. Roll back future runs through the guarded
   setting or prior trusted recipe, preserving completed evidence and
   reconciling attempt-owned temporary output first. Keep unrelated cache,
   Docker, model and COW policies under their own gates.

### Guarded implementation status — 2026-12-24

The Zstandard and Base OS XZ streaming paths are implemented for new
prepared recipes. The frozen `pib-stream-hash-policy` independently selects
each path. Both values remain 0. Changing a value requires staging and
preparing a new recipe snapshot. Existing prepared runs retain their
original worker and evidence.

The shared binary filter enforces the raw length when supplied and writes
provisional count and digest metadata after flushing. The Zstandard boundary
checks all pipeline exits and output size before publishing a complete
candidate without replacement. Base OS extraction checks decoder completion,
the official raw length and SHA-256 before promotion. The download cache
and independent publication checks remain unchanged.

Local validation used x86_64 WSL on 2026-12-24, on a working tree based on
`cdf5a08`. `python3 tests/test-portable-builder.py` passed 36 tests,
including eight stream and acquisition fixtures. The standalone
`python3 tests/test-stream-hash.py -v` passed the same eight fixtures.
The GHCR recovery test and all `tests/test-*.sh` checks except
`test-portable-account-container.sh` passed. Bash syntax, LF bytes and
Python compilation were checked for the changed scripts.

The Docker-backed GHCR check and portable account container check were not
run because this environment has no usable Docker daemon. ARM64 paired
measurements, representative seed and variant recovery tests, and Imager
write/verify remain open. No production enablement is approved by these
local results. Apply each lane's performance and compatibility gates
independently before changing its frozen policy.

### Guarded COW and cache status — 2026-12-24

Base OS cache provenance and one retry for a confirmed invalid historical
archive are implemented. The official raw image digest and size remain
mandatory. Local acquisition and portable-builder fixtures passed.

The guarded COW worker is wired into the variant worker with
`cow_variants=0`. It includes device preflight, stream validation, guarded
cleanup and an explicit recovery command. Local mock tests cover validation
and cleanup. The integrated ARM64 worker and full device preflight passed on a private
copy. Controlled multivariant build acceptance remains open. The file-copy
lane remains the default.

The Docker-backed GHCR fixture passed on the ARM64 builder with Docker
29.10.2. It ran under the shared image-build lock and reported
`GHCR_DOCKER_LOAD=PASS`. The real daemon accepted the control image,
reported unpack errors for both corrupt layers, preserved the selected tag,
and the cache invalidation and verified re-download check passed. The
temporary test files and uniquely tagged images were cleaned up by the
fixture. Earlier interrupted SSH transfers may have left empty task-owned
directories under `/tmp/pib-ghcr-test-*`; inspect those separately.

### ARM64 synthetic COW integration — 2026-12-24

The isolated synthetic fixture passed on the ARM64 builder. It compared
variant and provenance files against the file-copy lane, checked ext4,
streamed the snapshot through Zstandard and independently verified decoded
length and SHA-256. The seed digest remained unchanged. An undersized store
was rejected, simulated interruption cleaned up, and an injected teardown
failure retained state that the guarded recovery command removed.

The fixture reported `COW_FIXTURE=PASS` under the shared build lock in a
private mount namespace. It used synthetic files and did not publish or run
the production build. It did not exercise the complete production image
preflight, a real filesystem-exhaustion event, or an end-to-end multivariant
build. COW remains disabled. The deployment-worker acceptance gate remains
open until an appropriate controlled environment is available.

The temporary synthetic staging directory was subsequently matched by
file hashes and removed. The cleanup command reported
`COW_STAGING_CLEANED` and `MATCHED_AND_CLEANED 1`.

The separate WSL failure-guard fixture also passed. It filled a private
16 MiB tmpfs to ENOSPC, confirmed the headroom guard rejected setup, and
injected a missing snapshot target after loop allocation. Cleanup preserved
the seed and detached the owned loops. WSL's kernel itself rejected a real
snapshot target, and the same cleanup check passed there. These checks cover
setup failure handling. They do not simulate exhaustion of a live snapshot
during a production edit or compression.

### ARM64 full preflight and worker — 2026-12-24

The full device-aware preflight passed on a private copy of a published
15,556,772,352-byte image. The separate worker fixture then invoked the
guarded COW worker end to end on a private copy, including full preflight,
direct Zstandard streaming and mapper health checks. Independent decoding
matched the recorded raw length and SHA-256, the compressed hash matched,
and the seed still matched the published raw digest. The fixture reported
`COW_WORKER_FIXTURE=PASS`; both working and staging directories were removed.

This used the published variant from the frozen lock. It did not run a fresh
multivariant PIMOD build or publish an artifact. The controlled deployment
build and enablement gate remain open. COW stays disabled by default.

### ARM64 failure injection — 2026-12-24

The isolated synthetic ARM64 fixture passed actual SIGTERM injection during
the mounted edit and during the streaming compression process. It also
exhausted a private 4 MiB tmpfs backing store and confirmed the snapshot
failure was detected. The headroom guard was bypassed only inside this
test to force the exhaustion. The seed stayed unchanged and owned resources
were cleaned up. The test reported `COW_SIGNAL_FIXTURE=PASS`.

The SSH connection reset during the first attempt. A later probe confirmed
its temporary directories were gone. The repeat ran with a 180-second
timeout and a persistent result log. Its exit status was 0, and the staging
directory was removed after checking the file hashes and result.

The remaining gate is a fresh controlled multivariant build on the single
existing ARM64 builder during an authorized quiet window. The working
builder and public publication remain unchanged, and COW stays disabled.

### ARM64 non-seed worker acceptance fixture — 2026-12-24

The isolated worker fixture passed on a private copy of the published
`pib5edu` image. It extended only the private fixture lock to allow
`pib4edu`, ran the guarded worker for that non-seed variant, passed the full
device preflight, and independently decoded and verified the raw and
compressed hashes. The private seed remained unchanged. The worker reported
`COW_WORKER_FIXTURE=PASS`, and the working and staging directories were
removed. The fixture changed no published inputs.

This is a non-seed worker test using an existing published image. A fresh
controlled multivariant PIMOD build on the existing builder remains the
enablement gate. Schedule and isolate it as described in step 4. The
file-copy default and publication and first-boot gates remain unchanged.

### Controlled ARM64 multivariant acceptance — 2026-12-25

Run `20261224T225244Z-v0.7.24-442240` built the fresh `pib5edu,pib4edu`
matrix with Smart Chats enabled on the existing ARM64 NVMe builder. The
private mount namespace used independent stage and data directories and a
root-owned test recipe with `cow_variants=1`. The normal build lock was
held by the worker. Candidates were never published. The test retained its
private seed solely for independent verification.

The worker reported `E2_LOCKED_MATRIX_PASS`. Both variants passed device
preflight. The `pib4edu` stage completed through COW without file-copy
fallback, and the final mapper status was `snapshot 216/2097152 16`.
Independent compressed SHA-256, manifest checksum, decoded length and
decoded SHA-256 checks passed for both candidates. The retained seed matched
the `pib5edu` extracted identity. `ACCEPTANCE_VERIFIED=PASS` and exit 0
were recorded, and the private work directory was removed.

| Variant | Compressed SHA-256 | Extracted SHA-256 |
| --- | --- | --- |
| pib5edu | b55e8d57a3ea765fe30530cee698a8750441a045b0234f3b80e84bb2f1b09020 | 959616e1d37fdd3d6d9af20621692a30213ac305535ef0f6f681e523df4b3a7a |
| pib4edu | 1ef4da7b0e52181011e8647309be1756be0c1813599e8d57c5ca79b34c9cdc91 | 02161275c05d79eb0c203e2a00a4cda2471cac35dd8f95a9a8e9504cafd3acc4 |

Build wall time was 24 min 23 s, excluding preparation and independent
verification. PIMOD took 13 min 40 s, PiShrink 2 min 39 s, seed compression
2 min 50 s, and the COW variant stage 3 min 18 s. The last mapper status
is a point sample and does not establish peak COW allocation. The worker
reported 144203890688 free bytes at completion. This single acceptance run
does not establish a performance advantage over file-copy.

An earlier attempt stopped before PIMOD because the test compared extra
staged files against the frozen subset. The comparison was corrected and
the private work was cleaned before the successful fresh run. The file-copy
default remains unchanged. Enabling COW for future prepared runs is a
separate rollout decision. Publication and hardware first-boot checks remain
required for release artifacts.

### Cache decision revisited — 2026-12-25

The generic cache `get` and `fetch` hit paths now copy and SHA-256
in one pass into a private temporary file, then atomically replace the
destination after verification. A failed check preserves the previous
destination. The object lock remains held throughout. This removes one
source read on these paths. The special historical Base OS archive hit
continues to use its existing provenance and extracted-image verification
flow. Cache import and independent downstream checks are unchanged.

The Linux portable-builder suite passed 41 tests, including the new
single-pass hit and corrupt-object destination-preservation test. No new
ARM64 performance measurement was made for this exact implementation.

Reflink support already exists in the non-seed variant worker via
`cp --reflink=auto --sparse=always`. The builder's ext4 filesystem rejected
`--reflink=always` in the earlier probe. Prepared-run forks use hard
links for immutable input trees on the same filesystem. The generic
download cache currently makes independent copies.

Given infrequent Base OS changes and repeated preparations, a decoded
Base OS cache is now a worthwhile guarded candidate. Key it by the official
extracted SHA-256 and size, retain the archive and provenance, and publish
only fully verified decoded objects atomically under the existing lock
order. Materialize independent run inputs with a reflink where supported or
a verified copy. Use hard links only after proving all consumers and aliases
cannot mutate the shared inode. Preserve standalone prepared runs after
eviction and the XZ fallback. Budget roughly 5.42 GiB per decoded version
for the observed base, plus run copies and temporary space. Measure warm-hit
cost against XZ decode and include integrity reads, retention and eviction
before enabling. No decoded cache is implemented by this decision.

## Remaining implementation and rollout

Deliver the work in independently reviewable changes. Use the existing
[validation commands](portable-builder-validation.md) after each change.
Device-backed acceptance uses a disposable environment. Use the shared ARM64
builder only in a separately authorized quiet window with fresh run IDs,
isolated caches and output, known storage headroom and the production build
lock. Capture the effective recipe digest, host and tool versions, before
and after filesystem usage, result logs and both image identities. Keep
the candidate and the Raspberry Pi Imager catalog private during testing.

### 1. Qualify the integrated code on the renamed host

- [ ] Prepare one new run from the neutral recipe with
  `stream_zstd_hash=0`, `stream_xz_hash=0` and `cow_variants=0`.
  Verify the staged and root-owned recipes agree, the four helper files
  are frozen in the exact manifest, and an existing neutral-name run can
  still validate and select the snapshot associated with its own manifest.
  Confirm the new preparation resolves fresh source metadata and an
  offline build or fork of frozen inputs survives cache eviction.
- [ ] Record the base path for generic `Cache.get` and `Cache.fetch`.
  With the object lock held, the digest and optional size are computed
  during the copy to a private destination and promotion occurs after
  verification. This removes one source read. Compare the exact new
  implementation against the previous two-read path with real cache
  objects under cold and warm pages. Verify hit transfer counters,
  destination preservation, object integrity and fetch recovery when the
  hit is corrupt. Keep the historical Base OS archive alias policy and
  independent downstream verification. Do not infer this optimization's
  gain from the earlier copy-only benchmark.
- [ ] Qualify the compression and XZ options independently using the
  [streaming acceptance sequence](#accepted-streaming-hash-implementation-sequence).
  Keep Zstandard framing, preflight, exact count, full pipeline completion,
  safe promotion and independent readback. For XZ, cover both official
  compressed-digest and historical raw-digest cases. Change only the
  passing flag in a new frozen recipe. To roll back, use the previous
  policy for newly prepared runs and retain any failed attempt evidence.

### 2. Decoded Base OS caching — deferred rollout

The opt-in decoded-cache prototype exists. ARM64 full-copy trials on the
current ext4 filesystem were slower than XZ with downstream validation.
Keep `decoded_base_cache=0` for new runs. Protected hardlinks remain a private
prototype and require a privileged publisher and write-protection acceptance.
Pre-shrink PIMOD COW is also deferred. See the [complexity review](optimization-complexity-review.md#decoded-base-os-cache)
and [PIMOD feasibility](#pimod-working-copy-feasibility) for measured costs
and conditions to revisit.

The checklist below records the original design and acceptance requirements.
Unchecked entries are historical requirements for reconsideration.

- [ ] Start with the existing `pib-acquire-base-os` acquisition path and
  `pib_download_cache.py` object and alias locks. Design a separate
  decoded object namespace keyed by the catalog's official raw SHA-256
  and byte length. Resolve the live catalog before lookup, retain the
  XZ archive and its provenance independently, and let the currently
  pinned metadata determine valid compressed digest and size where
  supplied. A cache alias cannot establish that the current catalog
  supplied the historical compressed digest. Document the lock order
  across raw identity, archive object, decoded object and eviction.
- [ ] Add a private same-filesystem decode target. Enforce the expected
  length while decoding, verify the official raw digest, check decoder
  success and written size, then atomically promote and record the
  verified object. When the catalog omits a compressed digest, prototype
  feeding the already verified miss decode to both cache publication and
  run materialization so the archive is decoded once. Admit concurrent
  readers only after the object is fully published. Leave incomplete
  archive transfers resumable and keep the existing XZ lane as fallback.
- [ ] Materialize an independent `inputs/base-os.img`. On ordinary
  filesystems, hash while copying under the object lock. On filesystems
  with verified clone support, clone explicitly and verify the resulting
  bytes unless a separate immutable-storage verification design has
  passed review. Charge about 5.42 GiB per observed decoded version,
  plus the compressed object, write attempts and independently
  materialized run inputs. Define byte and age limits and include decoded
  objects and partials in dry-run cleanup and lock-aware eviction. A
  prepared run and its forks must survive eviction and offline retry.
- [ ] Extend the cache and acquisition fixtures for cold, warm and resumed
  downloads, cache contention and concurrent eviction, truncated XZ,
  incorrect catalog digest and size, same-length corruption, replacement
  between lookup and read, interrupted writes, ENOSPC, and stale or
  missing provenance. Confirm invalidation targets only the unchanged
  corrupt object, the archive fallback gets one retry, and storage/I/O
  errors preserve run state. Exercise old cache/run data without the new
  decoded namespace. Use the Section 1 measurement gate with decode,
  verification, materialization, peak allocation and retention costs
  included. Disable new decoded writes and lookups to roll back. Prune
  the new namespace through its own locks after checking for active users.

### 3. Evaluate reflinks and writable working copies

- [ ] Add a disposable same-filesystem probe matching the real source and
  destination mounts. Compare an explicit successful reflink with a
  verified sparse copy, and record failure on the current ext4 builder.
  A clone has a separate inode. Check that writes, chmod, truncation,
  deletion and cleanup on the clone cannot change the cache or frozen
  input. Test cross-filesystem and clone-unsupported fallback and report
  the actual lane. Keep independent verification at trust boundaries.
  Existing prepared-run hard links are an input-tree mechanism and
  require a full alias and ownership audit before any broader use.

#### Deferred option — device-mapper COW for the Base OS working image

**Decision, 2026-12-25: defer implementation.** On the current ext4 builder,
a synthetic Base OS snapshot reduced setup from 28.548 s to 0.034 s, with
approximately 4.37 GiB allocated by the sparse copy. The random-write fixture
nearly filled its 128 MiB COW store. It did not include PIMOD installation,
`PUMP`, PiShrink or export. The observed 13 min 40 s PIMOD stage and
24 min 23 s total build give context for the roughly 28.5 s setup saving.
Its end-to-end benefit remains unmeasured.

This would apply to the writable PIMOD target before shrink. Protected
decoded-cache hardlinks can accelerate read-only acquisition and share the
same inode. They cannot provide an independently writable working image.
The existing opt-in variant snapshot starts from the already-shrunk seed.
Streaming hashes and compression address separate passes. Prefer qualifying
those paths first, and profile PIMOD copy, zero-fill, writeback and shrink
before revisiting this option.

If profiling justifies it, evaluate the regular-file reflink/INPLACE path
where supported. For the no-reflink case, a mapper would need a read-only
verified origin, correctly aligned zero-backed growth for `PUMP 40G`, a
bounded private writable store, and adapters for PIMOD's file/loop assumptions
and PiShrink's regular-file truncation. Verify partition geometry, exact
export length, flushes, snapshot health and recovery of owned devices.
Materializing a regular file for shrink or export may consume the saving.
Use the ordered feasibility checks below and the Section 1 performance gate
before proposing enablement. Keep the existing path available for new runs.
#### PIMOD working copy feasibility

The current Pifile reads the verified base image with `FROM` and writes a
private regular file with `TO`. The pinned PIMOD setup copies the local base
to that file. `PUMP 40G` appends zero-filled growth sized by its argument,
then extends the root partition and filesystem. The resulting device length
includes the base image and the added space. The worker runs pinned PiShrink
on the completed file before seed preflight. The existing variant COW lane
snapshots the exact length of an already-shrunk seed. A mapper passed to
PIMOD as `TO` would receive a full base copy, and `PUMP` rejects a block
device. PiShrink checks for a regular file, uses a partition-offset loop
and truncates the image after shrinking it.
[Pinned PIMOD setup](https://github.com/Nature40/pimod/blob/27a294976825366e1faca7df03deea0cc0a5efe8/stages/10-setup.sh),
[pinned PIMOD growth](https://github.com/Nature40/pimod/blob/27a294976825366e1faca7df03deea0cc0a5efe8/stages/20-prepare.sh),
[pinned PiShrink](https://github.com/Drewsif/PiShrink/blob/a5f9463c01607ab07402c7e75c9cfd4bb3a0e886/pishrink.sh),
[locked worker](../recipe/pib-build-worker).

Run the following experiments in order, advancing only after each preceding
check passes. Use private files and disposable fixtures first. Any use of
the shared ARM64 builder requires an operator-authorized quiet window, an
idle worker, reserved headroom and an agreed stop time. Use private input
copies, run IDs and cache directories, a private mount namespace and
owned, uniquely identified devices. Coordinate exclusive access with the
normal build lock. Keep production runs, caches, tool pins and publication
out of the experiments. Use an isolated guest or disposable worker for
forced storage exhaustion and teardown failures.

1. **Establish the regular-file baseline.** Trace the exact PIMOD and
   PiShrink pins from `FROM` through copy, `PUMP`, partition and filesystem
   growth, mount and chroot, APT and app setup, finalization, shrink,
   verification and cleanup. Record the base length, actual added bytes
   and partition layout. Distinguish base materialization, zero writes and
   writeback from package downloads and installation. Freeze identical
   inputs and tools, including signed package indexes and versions, as in
   [Section 1](#1-measure-the-baseline-on-a-dedicated-arm64-worker).
2. **Try the regular-file alternative.** On a filesystem where the explicit
   reflink probe succeeds, clone the verified input to a private regular
   file and audit whether pinned PIMOD `INPLACE` preserves the build
   semantics on that clone. Compare it with the unchanged `FROM`/`TO`
   baseline on the same filesystem. Exercise the unsupported-filesystem
   fallback separately. Check the original input digest and length before
   and after each run. Include `PUMP` and PiShrink costs even if the clone
   itself is cheap.
3. **Prove mapper geometry and shrink on disposable fixtures.** Compare a
   read-only origin spanning the exact baseline grown extent, with the
   base sectors followed by a zero-backed tail, against a privately
   materialized sparse origin if preparation cost justifies it. Give the
   snapshot a private, bounded writable store. Confirm sector units and
   alignment, tail read semantics, disk and root partition extent,
   partition rescans, filesystem growth, mount ownership, flush ordering
   and mapper health. Determine which PIMOD file and loop assumptions
   require an adapter and verify that growth neither reextends the device
   nor fills its COW store with redundant zero writes. Compare a checked
   shrink adapter and exact-length post-shrink export with materializing a
   regular file for pinned PiShrink. Account for all bytes copied and
   verify the calculated final length and partition bounds independently.
4. **Compare full runs after fixture recovery passes.** First exercise
   interruption, a full COW store, backing-storage exhaustion, late I/O
   errors and failed teardown on disposable resources. Require an
   unchanged origin digest, no eligible partial artifact and guarded
   recovery of owned mounts, partition mappings, mappers, loops and files
   before retry. Then run alternating paired baseline and treatment builds
   from equivalent frozen inputs on the same ARM64 filesystem. Keep
   persistent and page-cache conditions comparable without changing
   global cache state on the shared builder. Record stage and end-to-end
   elapsed time, user and system CPU time, logical read/write bytes,
   physical NVMe reads and writes, peak allocated space and free-space
   low-water mark, changed chunks and COW high-water mark. Include
   origin preparation, expansion, writeback completion, shrink, export,
   preflight, compression, independent verification and cleanup in both
   lanes. Include any extra copy needed to hand off a regular seed.

Advance only if the existing build and Imager checks pass, the base input
still verifies, partition layout and shrink bounds match the baseline
contract, and package inventory, variant, embedded provenance and offline
boot behavior are equivalent. Independently check the compressed and
decoded lengths and hashes against each run’s own records. Compare raw
bytes only for deterministic fixture operations. Apply the Section 1
performance gate to the full cost and compare with verified reflink where
it is available. Reserve headroom for COW data and metadata, any regular
file materialization and the output at the same time.

Stop if the design needs a writable shared origin or an unaudited tool
fork, the geometry or output length cannot be verified independently,
recovery cannot identify and reclaim every experiment resource, or
worst-case headroom cannot be bounded. Stop if savings fail the measurement
gate. Recover owned experiment state before releasing the builder, then
use the current regular-file flow for new runs. Any adapter, acceptance
build or production enablement requires a separate decision.

### 4. Measure validator rereads at each boundary

- [ ] Trace `pib-finalize-inputs`, `pib-prepare-inputs` completion and
  `pib-build-control start` through the installed validator, then
  `pib-build-worker` through the frozen validator. Trace prepared-run
  fork validation separately through `verify-prepared`. Include
  `pib-image-preflight`, candidate resume/repair, manifest generation
  and publication as distinct consumers. For each pass, capture files,
  logical bytes, backing-device reads, cache state, wall time, process
  identity, the source of the expected digest, and the interval during
  which other processes can change the bytes. Keep status polling on its
  current inexpensive metadata path.
- [ ] Start with repeated reads of the same stable descriptor within
  one process, or combine a necessary copy with verification. For a
  cross-stage change, first demonstrate that prior evidence is bound to
  the exact opened bytes and selected recipe, is generated by a trusted
  verifier, and stays valid across restart, cancellation and ownership
  changes. An operator-owned JSON receipt, inode number, timestamp or
  run ID cannot authorize a privileged skip. Retain independent
  verification across operator-to-root, admitted-to-running worker,
  guest/host transfer and candidate-to-publication boundaries without
  protected immutable storage and an approved handoff design.
- [ ] Benchmark Base OS, containers and payload reads separately.
  Extend the frozen-lock and worker fixtures with same-size mutation,
  swapped or replaced inode, symlink, incorrect receipt/recorded digest,
  stale or interrupted evidence, old frozen recipe and a corrupt
  candidate at publication. Require identical rejection and Imager
  hash/size results. Accept a change only when it passes the Section 1
  measurement gate. Revert to full validation at each boundary on
  any integrity or compatibility regression.

### 5. Decide the non-seed COW rollout

The default remains file copy. The worker still requires 30 GiB free before
attempting COW. COW forces streaming compression for the variant even when
the general stream flag is off. Compare both lanes with the same streaming
path to isolate COW costs. The prior education-pair build established
correctness for its recipe, with no paired performance control.

- [ ] Carry forward the [controlled ARM64 result](#controlled-arm64-multivariant-acceptance--2026-12-25)
  as historical correctness evidence for the prior recipe. Run a fresh
  controlled candidate with the renamed recipe before flipping the default.
  Verify current rendered work root, shared lock, mapper identity and
  embedded paths. Use the education pair with a separate control
  file-copy run from equivalent frozen inputs. Check both device
  preflights, independent compressed and decoded hashes and sizes,
  semantic variant/provenance equality, unchanged seed, mapper peak
  allocation and actual progress through the COW lane.
- [ ] On a disposable worker, confirm pre-edit setup failure returns to
  file copy only after confirmed cleanup. Inject active snapshot
  exhaustion, late I/O error, SIGTERM and teardown failure. Require no
  eligible incomplete candidate, no removal of foreign devices, and a
  retry only after owned resources are recovered. Record the released
  lock, absent mappings and loops and restored storage headroom.
- [ ] Compare paired COW/file-copy timing, physical I/O, and peak disk
  use from the same seed. Require the established performance and safety
  gates and independent Raspberry Pi Imager verification. Use
  conditional enablement only after a separate rollout decision. To
  roll back, set `cow_variants=0` for newly prepared runs, keep earlier
  frozen configurations intact, and use the exact frozen helper's
  guarded recovery for retained attempts once their worker has stopped.
  KVM is evidence for the covered boot path. Release acceptance still
  needs the required physical first-boot checks on authorized hardware.

## Decoded cache prototype and validation instrumentation

The opt-in `decoded_base_cache=1` path stores a verified raw image under
`decoded-base-os/<official-sha256>.img`. It keeps the existing archive
acquisition and provenance checks. On a hit it creates a separate inode
with Linux FICLONE when supported, otherwise copies while hashing. It
verifies the resulting bytes before publishing the run input. The cache
object is never exposed as a writable hard link. A miss decodes with a
bounded byte count, verifies the official digest and size, synchronizes
and atomically publishes the object. Per-identity locks serialize
materialization and eviction. Inspect, prune, clear and aged temporary-file
cleanup include the new namespace.

The existing archive acquisition may already decode an archive on a cold
miss when the catalog omits its compressed digest. This prototype retains
that check. Combining that decode with publication of the raw object remains
a separate optimization. A warm hit still materializes and verifies the
entire raw image. Reflink reduces writes where supported and still requires
a verification read. Each retained version consumes roughly 5.42 GiB for
the observed base, in addition to archives and run inputs.

Set `PIB_IMAGE_VALIDATE_METRICS=1` to report per-input logical bytes and
elapsed validation time. This instrumentation preserves every existing
verification boundary. Removing a validation pass requires measured
benefit and protected evidence bound to the exact bytes; mutable receipts
cannot authorize a privileged skip. Physical I/O and peak storage need
separate host measurements.

The decoded cache remains disabled by default. Local tests cover cold and
warm materialization, corruption, independent writes, eviction under lock
and invalid inputs. ARM64 filesystem, performance and failure-injection
acceptance remain open. Roll back by setting `decoded_base_cache=0` for
new preparations. Existing prepared runs remain self-contained.

### ARM64 decoded-cache trial — 2026-12-25

[Manual ARM64 trial](https://github.com/johnd0e/pib-image-builder/actions/runs/51761613635)
passed at `13e5b5e` on the existing builder. It used the real
1,186,986,032-byte XZ archive and verified the official 5,821,693,952-byte
raw identity. The test held the shared build lock, used a private directory
on NVMe, and removed the private work. No production policy or cache changed.

| Path | Wall seconds | CPU seconds | Read bytes | Write bytes |
| --- | ---: | ---: | ---: | ---: |
| XZ + raw hash, median of 3 | 38.079 | 82.372 | 1,815,175,168 | 4,507,172,864 |
| Decoded hit, median of 3 | 40.767 | 7.844 | 5,821,710,336 | 5,821,710,336 |
| Decoded cold, 1 run | 85.424 | 94.677 | 6,061,879,296 | 11,643,404,288 |

The filesystem selected copy on every decoded hit. Warm hits used about
90% less CPU but took about 7% longer at the median and wrote about 29%
more process-attributed bytes. The cached raw file allocated 5,821,698,048
bytes; the baseline output allocated 4,502,409,216 bytes. The decoded
path also needs an independent run input.

These are isolated materialization timings including output synchronization
and integrity verification. The test requested per-file cache eviction
advisory only, alternated the warm and baseline trials, and did not measure
a full preparation or build. Process I/O counters include waited-for
children and can reflect filesystem caching. Keep `decoded_base_cache=0`
by default on this host. Reconsider on a reflink-capable filesystem or
under a CPU-constrained workload after measuring full preparation costs.

### ARM64 read-only decoded-cache trial (2026-12-25)

[Manual comparison](https://github.com/johnd0e/pib-image-builder/actions/runs/51765026181)
passed at `0f4af57` on runner `pib-image-builder-demo`. The stage was on
ext4 at `/dev/nvme0n1p2` and held
`/run/lock/pib-image-build.lock`. Free space after staging the archive was
210,032,504,832 bytes. The workflow removed its private files after the
trial. It reused the same verified 1,186,986,032-byte XZ archive and official
5,821,693,952-byte raw image identity as the first trial.

The script rotated four lanes over three rounds. XZ extracted and verified
a run image. Copy hashed the decoded source while writing and synchronizing
a separate run image. Direct read-only use hashed the cached image through a
read-only file descriptor. The hardlink lane added a run-local name for the
same inode and verified it. Every lane then ran a second full SHA-256 and
length check to represent the downstream Base OS validator read.

| Lane | Acquisition s | Downstream s | Total wall s (range) | CPU s | Read bytes | Write bytes | New raw allocation bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| XZ + hash | 32.056 | 4.792 | 36.793 (36.578–45.316) | 87.523 | 1,862,254,592 | 4,507,172,864 | 4,502,409,216 |
| Decoded copy + hash | 32.280 | 13.542 | 45.785 (45.736–46.260) | 13.097 | 10,164,068,352 | 5,821,693,952 | 5,821,698,048 |
| Decoded direct read-only | 16.180 | 4.618 | 20.792 (20.752–20.825) | 10.035 | 5,821,693,952 | 0 | 0 |
| Decoded private hardlink | 16.248 | 4.612 | 20.860 (20.753–20.921) | 10.014 | 5,821,693,952 | 0 | 0 |

Times and bytes are medians. Acquisition is calculated within each trial
before taking the median. Linux process I/O counters include waited-for
children. The test requested per-file page eviction for the private source
before each trial and left the downstream hash to use the resulting page
cache. That hash read the full 5,821,693,952 logical bytes in every lane.
It incurred a median 4,342,366,208 attributed storage-read bytes for the
copy and zero for either zero-copy lane. Validator costs can rise if other
preparation steps evict these pages. See the [job log for all samples](https://github.com/johnd0e/pib-image-builder/actions/runs/51765026181/job/160028846075).

The XZ archive was about one fifth the raw length and the XZ lane recorded
the fewest total storage-read bytes. The zero-copy lanes avoided both
decompression and run-image data writes. Hardlink reduced median wall time
by 43% relative to XZ, with savings of 24.563, 15.657 and 15.933 seconds in the
three paired rounds. Full copy was 24% slower at the median than XZ.

Staging and hashing the existing local archive took 6.300 s, 1.866 CPU s,
1,186,992,128 attributed read bytes and 1,186,988,032 write bytes. The
separately timed bounded decode, streamed hash, synchronization and full
readback to fill the raw cache took 36.420 s and 91.638 CPU s. It read
2,868,912,128 bytes, wrote 5,821,693,952 bytes and retained 5,821,698,048
allocated bytes alongside the archive. The readback took 9.376 s. Charging
the full fill to later hardlink uses, three uses cover the fill at these
medians. Archive staging is common to this comparison. The timings cover
Base OS acquisition and hash reads in isolation. Full preparation, fresh
downloads, PIMOD and eviction under production load remain unmeasured.

The disposable fixture confirmed that a write through one hardlink changes
the other and that unlinking one name leaves the remaining name and its
allocated data intact. The read-only descriptor and file mode used in the
timing are test controls. Production use requires protection against
writes through every alias, binding validation and consumer reads to the
same bytes, and eviction accounting for links retained by prepared runs.
The current validator and Pifile renderer require resolved paths inside the
run directory, so an external cache path cannot be used directly with those
helpers. Keep `decoded_base_cache=0` for newly prepared runs pending
isolation, lifetime and full-preparation acceptance.

### Protected hardlink follow-up (2026-12-25)

The [ARM64 capability probe](https://github.com/johnd0e/pib-image-builder/actions/runs/51767515926)
returned `EOPNOTSUPP` (95) for fs-verity on the existing filesystem.
The probe removed its private files. It did not run the full-size protected
hardlink benchmark or a full preparation. No filesystem features or mount
settings were changed.

A separate private WSL ownership probe
(`tests/experiments/hardlink-ownership.py`) passed. A root-owned, read-only
inode linked into a directory owned by an unprivileged user could not be
chmodded or opened for writing by that user. Removing the cache name left the
run link readable, and the user could remove the run link. This is a local
permission experiment, not ARM64 acceptance or a production implementation.

The ownership approach would require a narrowly scoped privileged publisher
and link creator on the builder. The builder user cannot generally create a
hardlink to a root-owned read-only file when protected hardlinks are enabled.
Before considering deployment, review path confinement, atomic publication,
validation of the same inode consumed by preparation, concurrent access,
cleanup and space accounting for surviving links. No privileged helper was
installed. Keep the decoded-cache policy disabled until a reviewed prototype
passes lifecycle tests and a full ARM64 preparation comparison.

### Private hardlink publisher prototype (2026-12-25)

[Prototype](../tests/experiments/hardlink-prototype.py) runs only as root
in an isolated Linux test environment and uses a temporary directory.
It is not a service, sudo command or production integration. The WSL run
`python3 tests/experiments/hardlink-prototype.py` passed. It checked bounded
publication, rejection of incorrect and oversized input, reuse, fixed-name
hardlinks, refusal to overwrite an existing destination, unprivileged write
and chmod denial, and eviction only after the run link was removed.

The prototype assumes a trusted root-owned cache directory and receives an
already-open run directory descriptor from its caller. It rehashes the cache
object on each link and eviction. These results do not establish production
performance or protection of a consumer that reopens a mutable run pathname.
The real integration must define a restricted authenticated interface, trusted
directory traversal, resource limits, crash recovery and a way to bind the
validated inode to consumer reads. Verify these properties before any host
installation. ARM64 privileged publication and full preparation remain untested;
the default policy remains disabled.

### ARM64 prototype mechanics (2026-12-25)

The [ARM64 run](https://github.com/johnd0e/pib-image-builder/actions/runs/51769310980)
reported `SAME_USER_FIXTURE=PASS WRITE_PROTECTION=UNTESTED` on the existing
builder. It verified publication, reuse, linking and link-aware eviction on
the NVMe filesystem using private temporary files under the build lock.
Noninteractive sudo was unavailable, so the root ownership and write-denial
checks remain verified only in WSL. This ARM run did not perform a full
preparation or measure throughput. The workflow now explicitly requires an
unprivileged runner and never invokes sudo. No host configuration or
production cache policy was changed.

### Eliminate repeated protected-cache reads (2026-12-25)

The [private prototype](../tests/experiments/hardlink-prototype.py) now hashes
and checks size while publishing a new object. Cache hits, link creation and
eviction inspect the protected object's type, owner, mode and size without
reading its contents. This relies on the cache directory being writable only
by the trusted publisher and on published objects having no writable handles
or aliases. The prototype is not installed on the builder.

The WSL root and same-user fixtures passed. Tests forbid SHA-256 calls during
cache hits, linking and eviction, and simulate same-size privileged corruption
to demonstrate that metadata checks alone cannot detect it. The existing
`pib-validate-build-lock` still hashes the run image against the build lock
during finalization and before building. Keep that check for the proposed
integration. On a confirmed digest failure, invalidate the protected cache
entry before retrying; do not loop on a corrupt entry. A real helper must
also bind the validated inode to the consumer and enforce trusted paths.

The optimization removes an extra full read from the helper. It does not
remove the downstream validator read. The [ARM64 same-user fixture](https://github.com/johnd0e/pib-image-builder/actions/runs/51770175507) passed. No full-size timing or ARM64 privileged
acceptance was performed for this revision.
