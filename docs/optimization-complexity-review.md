# Optimization complexity review

## Decision and scope

The operator chose to retain the current implementations for now. This review
records where simplification could be considered later. It does not authorize
removal, changing frozen policy defaults, or new host configuration. The
[optimization assessment](build-optimization-assessment.md) records the outcomes and
rollout gates. The [current guide](build-optimizations.md) describes the
supported behavior.

The values below are retained here so the evidence remains useful if Actions
logs are removed. A link identifies the originating run where available.
Measurements are scoped to the tested revision, machine and workload. They are
not additive estimates of total build savings.

At review time the frozen policy has `stream_zstd_hash=0`,
`stream_xz_hash=0`, `cow_variants=0` and `decoded_base_cache=0`.
Existing prepared runs retain their frozen settings. Generic verify-and-copy
and prepared-run input hardlinks are separate existing behavior.

## Decisions for future review

| Area | Recommendation | Reason and simplification opportunity |
| --- | --- | --- |
| Streaming Zstandard hashes | Qualify first | Largest measured stage gain. Keep one bounded producer pipeline and independent artifact checks. Retire the duplicate producer hash path only after integrated acceptance and a deliberate rollback decision. |
| Non-seed device-mapper COW | Keep opt-in pending paired comparison | Large setup and allocation saving on a shrunk seed, but privileged device lifecycle and recovery add complexity. Keep the ordinary sparse/reflink copy fallback. Consider retaining only the simpler path if peak-space or stage gains fail the gate. |
| Generic cache verify-and-copy | Keep | Existing small change removes a source pass under the lock and atomically promotes verified bytes. Avoid another cache framework for a small timing gain. |
| Streaming XZ hash | Conditional | Modest and variable benefit. If the integrated path fails to improve preparation materially, remove the extra stream mode and retain the simpler decode-and-verify path. |
| Decoded cache with full copy | Do not roll out on current ext4 | More write traffic and slower than XZ. A verified reflink could change the trade-off on another filesystem. Keep the experiment record; consider removing the unused opt-in path once its consumers and frozen-run compatibility are reviewed. |
| Protected decoded hardlink cache | Defer | Warm acquisition is faster, but a privileged publisher, ownership and inode lifetime rules are substantial new machinery. The prototype is private and is not installed. |
| Base OS device-mapper COW before shrink | Defer | Synthetic setup savings are small relative to the build. PIMOD growth and PiShrink need adaptations. Profile the existing copy and zero-fill first. |
| Validator read reduction | Keep independent checks | Combine reads within one trusted process where useful. Cross-stage skipping needs evidence bound to the exact protected bytes. A mutable receipt is insufficient. |
| APT cache/mirror, prepared base layer | Defer | Profile network, package unpack and setup first. A prepared layer needs a complete dependency key, signed package inputs and exclusion of per-run state. |
| Sparse seed recovery | Separate correctness from performance | Recover into a temporary file, verify length and digest and promote atomically before use. Sparse decoding is optional and needs an allocation benchmark. |
| OCI/payload archive tuning | Defer | Measure actual save, inspect, copy and import costs first. Any format change must preserve offline load, tags, digests and recovery. |
| Codec tuning, seekable output | Defer | Ordinary Zstandard is the compatibility baseline. Test only for a demonstrated inspection, CPU or storage need, including Imager compatibility. |
| Direct compression to storage, later variant reuse | Defer | Direct upload changes local retry and publication behavior. Cross-run reuse needs frozen provenance and an explicit compatibility contract. |

## Zstandard and both hashes

The full-size ARM64 ext4/NVMe trial used the v0.7.24 pib5edu image,
15,556,772,352 raw bytes and 7,653,909,318 compressed bytes. Baseline
compressed with `zstd -T0 -3` and then hashed both files. The native prototype
used tee and sha256sum on both streams, waited for children and synchronized
the output. Input eviction was advisory; execution order alternated.

| Pair | Baseline s | Stream s | Baseline read bytes | Stream read bytes |
| --- | ---: | ---: | ---: | ---: |
| 1 | 190.353 | 145.924 | 38,765,318,144 | 15,556,775,936 |
| 2 | 190.533 | 150.639 | 38,766,612,480 | 15,556,775,936 |
| 3 | 202.357 | 147.843 | 38,767,464,448 | 15,556,775,936 |

Median 190.533 s to 147.843 s, saving 42.690 s (22.4%). Process-attributed
reads fell about 59.9%. Median CPU rose from 397.763 s to 474.833 s (19.4%).
All outputs matched published compressed size and digest and independently
decoded to the expected raw identity. The frozen implementation uses a
different filter, so these numbers do not establish its exact speed. Compare
the integrated filter on the same image, including pipeline failure, output
length, standard frame compatibility and independent readback. Keep the
original path for frozen runs.

## XZ extraction and generic cache copies

The official base archive was 1,186,986,032 bytes and the raw image
5,821,693,952 bytes. The ARM64 trial synchronized outputs and independently
checked their raw identity. XZ baseline decoded then hashed; streaming hashed
while writing. The cache experiment compared separate verification and copy
with a combined pass.

| Pair | XZ baseline s | XZ stream s | Cache baseline s | Cache stream s |
| --- | ---: | ---: | ---: | ---: |
| 1 | 38.168 | 25.640 | 6.424 | 6.064 |
| 2 | 35.136 | 31.827 | 6.318 | 6.034 |
| 3 | 40.681 | 42.546 | 11.840 | 10.547 |

XZ medians 38.168 s and 31.827 s, a 6.341 s reduction. Pair 3 regressed.
Stream reads were about 1.187 GB versus 4.40–5.13 GB for baseline; CPU was
similar. Generic cache medians 6.424 s and 6.064 s, a 0.360 s reduction,
with about 1.187 GB read in either lane. The generic implementation passed
41 Linux portable-builder tests, including preservation of the old destination
on corruption. Its exact code has no new ARM64 timing. The historical Base OS
archive path can still decode twice on a cold miss without a catalog compressed
digest. Preserve the official raw identity check and resumable download locks.

## Variant COW

The real ARM64 prototype privately decoded a 15,556,772,352-byte published
pib5edu image. It compared file-copy and snapshot variant edits and passed
independent file-based preflight for both. The origin remained unchanged.

| Operation | File copy | Device-mapper |
| --- | ---: | ---: |
| Setup | 64.437 s | 0.035 s |
| Variant edit | 0.211 s | 0.103 s |
| Incremental allocation | 13,767,491,584 B | 94,208 B |

The snapshot full-range hash took 32.716 s. Setup excluded partition mapping.
This was one round with uncontrolled page cache. Allocation excludes the
shared seed, output and external filesystem metadata. It is not a peak-space
or end-to-end comparison.

A fresh unpublished ARM64 pib5edu/pib4edu build with COW enabled in a private
recipe passed both preflights and independent compressed and decoded hashes
and lengths. Total build was 24 min 23 s, excluding preparation and independent
verification. PIMOD took 13 min 40 s, PiShrink 2 min 39 s, seed compression
2 min 50 s and the COW variant 3 min 18 s. Final mapper status was
`snapshot 216/2097152 16`; it is a point sample, not the high-water mark.
The [acceptance record](build-optimization-assessment.md#controlled-arm64-multivariant-acceptance--2026-12-25)
retains artifact identities. There was no paired file-copy control.

The current worker still checks 30 GiB free before attempting a non-seed
variant, including COW. A smaller actual overlay does not lower admission.
Compare both lanes with the same streaming compression path, since the COW
lane itself uses streaming. Measure peak allocation, writes, wall time and
cleanup. Retain the safe pre-edit fallback and fail closed after edits.
Test exhaustion and teardown on disposable resources. Lowering admission
requires a bounded overlay budget and a separate decision. A single-variant
build receives no variant COW benefit.

## Decoded Base OS cache

The first ARM64 trial used the real archive and raw identity, private files
under the build lock on ext4 NVMe, with output synchronization and verification.
Reflink was unavailable and the decoded hit selected full copy.

| Path | Wall s | CPU s | Read bytes | Write bytes |
| --- | ---: | ---: | ---: | ---: |
| XZ + raw hash, median of 3 | 38.079 | 82.372 | 1,815,175,168 | 4,507,172,864 |
| Decoded hit, median of 3 | 40.767 | 7.844 | 5,821,710,336 | 5,821,710,336 |
| Decoded cold, one run | 85.424 | 94.677 | 6,061,879,296 | 11,643,404,288 |

Warm copy used about 90% less CPU but took about 7% longer and wrote about
29% more attributed bytes. The follow-up below included a second full
SHA-256 and length check to represent downstream validation. It rotated
four lanes for three rounds and requested per-file page eviction.

| Path | Acquisition s | Downstream s | Total median s (range) | CPU s | Read bytes | Write bytes | New raw allocation B |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| XZ + hash | 32.056 | 4.792 | 36.793 (36.578–45.316) | 87.523 | 1,862,254,592 | 4,507,172,864 | 4,502,409,216 |
| Decoded copy + hash | 32.280 | 13.542 | 45.785 (45.736–46.260) | 13.097 | 10,164,068,352 | 5,821,693,952 | 5,821,698,048 |
| Direct read-only | 16.180 | 4.618 | 20.792 (20.752–20.825) | 10.035 | 5,821,693,952 | 0 | 0 |
| Private hardlink | 16.248 | 4.612 | 20.860 (20.753–20.921) | 10.014 | 5,821,693,952 | 0 | 0 |

All lanes read 5,821,693,952 logical bytes for downstream validation.
The copy's second hash incurred median 4,342,366,208 attributed storage-read
bytes; the two zero-copy lanes reused page cache in this test. Page eviction
was advisory and later preparation can evict those pages. Counters include
waited-for children and are not whole-device measurements.

Staging the archive took 6.300 s in the follow-up. Decoding, streaming hash,
sync and full readback to fill the raw cache took 36.420 s and 91.638 CPU s,
with a 9.376 s readback. It wrote 5,821,693,952 B and retained 5,821,698,048 B
allocated alongside the archive. Hardlink saved 15.933 s at the median
(about 43%) versus XZ; paired savings were 24.563, 15.657 and 15.933 s.
Approximately three subsequent hits covered the fill at these medians.
[Run](https://github.com/johnd0e/pib-image-builder/actions/runs/51765026181).

A hardlink shares the inode and is not a writable COW clone. The test confirmed
writes through an alias affect the other name. Direct external paths violate
current run confinement. A protected publisher would need root-owned storage,
restricted path handling, atomic verified publication, safe link creation,
link-aware retention and corruption invalidation. The no-rehash prototype
checks metadata on hits and hashes on publication. WSL root/write-denial tests
passed. ARM64 same-user mechanics passed without write protection, and
fs-verity returned EOPNOTSUPP on this filesystem.
[Capability probe](https://github.com/johnd0e/pib-image-builder/actions/runs/51767515926)
and [no-rehash fixture](https://github.com/johnd0e/pib-image-builder/actions/runs/51770175507).
No privileged helper or full preparation was accepted on ARM64. Preserve
independent build-lock validation, which catches same-size corruption that
metadata cannot detect. Never make a writable PIMOD target a hardlink to cache.

## Base OS COW before shrink and PIMOD

One synthetic ARM64 trial used the verified 5,821,693,952-byte base and
8,192 deterministic scattered 4 KiB writes. Reflink was rejected on ext4.

| Lane | Setup s | Writes + fsync s | Full SHA-256 read s | Allocated B |
| --- | ---: | ---: | ---: | ---: |
| Sparse copy | 28.548 | 0.113 | 14.625 | 4,506,251,264 |
| Device-mapper | 0.034 | 2.967 | 12.537 | 133,660,672 |

Digests matched and the private origin was unchanged. The 128 MiB store nearly
filled (261056/262144 sectors); an 8 MiB store reported Invalid. One round,
uncontrolled page cache, no PIMOD installation, growth or shrink. The
roughly 28.5 s setup saving is about 2% of a 24 min 23 s build, an illustrative
ratio only. PIMOD copies FROM into a regular TO file and `PUMP 40G` grows the
file and filesystem. Pinned PiShrink requires a regular file and truncates it.
A mapper would need a read-only origin with aligned zero-backed growth,
bounded writable storage, adaptations for file/loop assumptions and shrink,
exact-length export, flush and guarded recovery. Materialization can erase
the saving. The [feasibility checks](build-optimization-assessment.md#pimod-working-copy-feasibility)
cover geometry, failure recovery and capacity.

Six historical PIMOD stages ranged from 11 min 06 s to 17 min 16 s, mean
13 min 49 s. Values were 13:50, 14:58, 11:39, 17:16, 14:06 and 11:06.
Variants and conditions differed. These do not identify the bottleneck.
Use existing APT diagnostics and time copy, zero-fill, writeback, package
installation and PiShrink separately before choosing further complexity.

## Simplification boundaries

The COW worker still requires 30 GiB free before attempting the snapshot.
Its low incremental allocation does not currently permit a low-space build.
The COW lane also uses streaming compression even when the general stream
option is off. Compare both lanes with the same compressor and hash path
before attributing savings to COW. A smaller admission limit needs a measured
worst-case store budget and an explicit fallback policy.

Candidate seed recovery currently decodes directly to the final raw path.
On failure this can leave a partial file. If this path is revisited, first
make recovery atomic and verify the decoded length and digest before promotion.
Sparse decoding is a separate space optimization. Keep frozen recipe helpers
available for existing runs when retiring any optional path.

The protected-hardlink no-rehash prototype passed WSL ownership tests and an
ARM64 same-user fixture. The ARM64 fixture could not establish write protection
without privileged execution. Its metadata-only hit cannot detect same-size
corruption. The downstream build-lock digest check remains necessary. The
prototype does not provide a production privileged interface or establish
full-preparation savings.
## Revisit rules

Use the assessment's performance gate as a starting point. Require a gain beyond
baseline variation, with at least 5% median end-to-end improvement or 10%
target-stage time, physical I/O or peak-allocation improvement, and at most
5% end-to-end regression in the other tested cache state. Compare paired runs
with the same inputs and tool pins. Include writeback, cleanup, retained
storage and required verification. These thresholds guide future decisions
and do not imply that every historical trial met them.

Review frozen-run compatibility and recovery before deleting an opt-in path.
Keep safety checks, provenance and independent Imager verification. Any
change to defaults or privileged host setup needs its own acceptance.
The current review changes documentation only.