# PIB image build optimization assessment

ARM64 trials measured lower compression time and non-seed variant setup cost.
Generic cache hits now verify during the copy. Integrated fixtures and a
fresh multivariant build established correctness for their tested scope.
Performance qualification remains open for the rollout configurations.
The [optimization guide](build-optimizations.md) describes
supported behavior. [Experiment status](experiment-status.md) tracks acceptance,
and this assessment retains benchmark samples, their limits and simplification trade-offs.

## Outcome

The current defaults are `stream_zstd_hash=1`, `stream_xz_hash=1`,
`cow_variants=1` and `decoded_base_cache=0`. The first three are enabled
for full-build qualification; decoded full-copy caching remains deferred.
Stage and prepare a fresh recipe snapshot for each policy change. Roll back by restoring the prior value for
new runs and retaining the helpers and policy for existing frozen runs.

The fresh ARM64 education-pair build passed with opt-in non-seed COW.
[Remaining rollout decisions](#rollout-decisions) cover
performance qualification and enablement.

## Streaming Zstandard and image hashes

**Implemented, opt-in.** The worker can count and hash raw bytes and encoder
output during compression. It verifies all pipeline exits and output length
before promoting a complete candidate without replacement. Independent
manifest and publication checks still apply.

**Evidence.** On the 15,556,772,352-byte ARM64 image, the native prototype
reduced median stage time from 190.533 s to 147.843 s (22.4%) and attributed
reads by about 59.9%, with 19.4% higher CPU time. The 7,653,909,318-byte
outputs matched the published compressed digest and the decoded identity.
The frozen helper uses a different filter. Local stream and acquisition
fixtures passed, and the controlled COW build exercised streaming for its
non-seed variant.

**Next.** Benchmark the exact integrated filter on seed and non-seed images
using `zstd -T0 -3` in both lanes. Test short input or writes, killed
processes, ENOSPC, non-overwriting promotion and candidate recovery. Require
identical decoded bytes, standard framing and at most 1% compressed-size
growth alongside the shared performance and Imager gates. Decide whether to
enable for new runs after integrated acceptance.

Full-size ARM64 ext4/NVMe prototype, alternating order with advisory input eviction and synchronized output. Reads are process-attributed. The prototype uses tee and sha256sum and differs from the integrated filter. Median CPU time rose from 397.763 s to 474.833 s.

| Pair | Baseline s | Stream s | Baseline read bytes | Stream read bytes |
| --- | ---: | ---: | ---: | ---: |
| 1 | 190.353 | 145.924 | 38,765,318,144 | 15,556,775,936 |
| 2 | 190.533 | 150.639 | 38,766,612,480 | 15,556,775,936 |
| 3 | 202.357 | 147.843 | 38,767,464,448 | 15,556,775,936 |

## Streaming XZ and Base OS acquisition

**Implemented, opt-in.** Bounded streaming verifies official extracted
length and SHA-256 before promotion. Preserve the official compressed
digest check when the catalog supplies one. Historical archive hits retain
their provenance, and confirmed invalid historical archives are invalidated
and downloaded once again. A cold miss without the official compressed
digest can still decode twice.

**Evidence.** The 1,186,986,032-byte archive expands to 5,821,693,952 bytes.
ARM64 prototype medians were 38.168 s for decode then hash and 31.827 s for
streaming, with one of three pairs regressing. Attributed reads fell from
4.40–5.13 GB to about 1.187 GB. Local acquisition fixtures passed.

**Revisit when** preparation profiling shows a material cost. Compare the
integrated path on cache hits, misses and resumed downloads with and without
official compressed digests. Test truncation, corrupted archive or decoded
bytes, wrong sizes and output overruns. Require identical locks, provenance
and offline behavior after eviction. Combining cold-miss verification and
run materialization is a separate, unimplemented option. Revisit it only if
the duplicate decode dominates measured cold preparation and existing
download locks and partial-transfer handling can be preserved.

ARM64 prototype pairs, with synchronized outputs and independent raw identity checks. XZ baseline decodes then hashes; streaming hashes while writing.

| Pair | XZ baseline s | XZ stream s | Cache baseline s | Cache stream s |
| --- | ---: | ---: | ---: | ---: |
| 1 | 38.168 | 25.640 | 6.424 | 6.064 |
| 2 | 35.136 | 31.827 | 6.318 | 6.034 |
| 3 | 40.681 | 42.546 | 11.840 | 10.547 |

## Cache materialization

**Generic verify-and-copy is in use.** Generic hits hash and copy under the
object lock, verify digest and optional length, then atomically promote the
private destination. Corruption leaves the previous destination intact.
Forty-one Linux portable-builder tests passed. The prototype moved the
median from 6.424 s to 6.064 s, with about 1.187 GB attributed reads in both
lanes. Exact-implementation ARM64 timing is open. If timing is needed,
compare the current path with the earlier separate-check path on warm and
cold pages, including corrupt-hit recovery.

**Decoded Base OS cache is implemented, opt-in.** It retains the compressed
archive and stores a verified raw object keyed by official SHA-256. A hit
uses FICLONE when supported or makes a verified copy. Both paths verify raw
identity and produce an independent run input. The separate namespace is
covered by cache retention. The tested ext4 filesystem rejected reflinks.
In the first trial, warm full copy took 40.767 s versus 38.079 s for XZ and
wrote about 29% more bytes, while using about 90% less CPU. The first cold fill took 85.424 s.
A follow-up including downstream validation
measured 45.785 s for verified copy and 36.793 s for XZ. Each retained raw
version added about 5.42 GiB. Keep disabled on this ext4 topology. Revisit
when a supported reflink filesystem or a different workload changes the
trade-off. Include fill, warm hit, validation reads, retention, eviction,
corruption, concurrent pruning and offline reuse in that comparison.
[Initial trial](https://github.com/johnd0e/pib-image-builder/actions/runs/51761613635)
· [follow-up](https://github.com/johnd0e/pib-image-builder/actions/runs/51765026181).

**Protected hardlink publishing is a private prototype.** In the same
follow-up, direct read-only access took 20.792 s and a private hardlink took
20.860 s, with no new raw allocation. Verified fill took 36.420 s, so roughly three
later hardlink hits covered it at those medians. A protected publisher has no privileged
ARM64 acceptance. The tested filesystem rejected fs-verity and the ARM64
same-user fixture established alias mechanics only. Direct external paths
conflict with run confinement. Revisit if the full preparation gain justifies
root-owned immutable storage, alias write protection, verified atomic
publication, link-aware retention and corruption handling. Preserve
independent build-lock digest verification. The [private prototype](../tests/experiments/hardlink-prototype.py)
checks identity metadata on hits and hashes on publication. Its WSL root
fixture passed write and chmod denial. [ARM64 capability probe](https://github.com/johnd0e/pib-image-builder/actions/runs/51767515926)
· [ARM64 mechanics](https://github.com/johnd0e/pib-image-builder/actions/runs/51769310980)
· [no-rehash fixture](https://github.com/johnd0e/pib-image-builder/actions/runs/51770175507).

Prepared-run forks already
hardlink input trees. Writable PIMOD outputs and variant images need a
separate inode.

Verified reflinks for other immutable cache materialization, combining
verification with import copies, and atomic promotion of an already checked
private object remain unimplemented options. Consider them when the exact copy
cost warrants a change. Keep verified independent copies across filesystems
and prepared-run inputs usable after pruning.

The decoded-cache follow-up alternated four lanes over three rounds. Each performed a downstream full logical read. Page eviction was advisory; zero-copy lanes reused page cache. Counters include waited-for children, not whole-device I/O. A hardlink shares its inode and cannot serve as a writable PIMOD target.

**Initial decoded-cache trial**

| Path | Wall s | CPU s | Read bytes | Write bytes |
| --- | ---: | ---: | ---: | ---: |
| XZ + raw hash, median of 3 | 38.079 | 82.372 | 1,815,175,168 | 4,507,172,864 |
| Decoded hit, median of 3 | 40.767 | 7.844 | 5,821,710,336 | 5,821,710,336 |
| Decoded cold, one run | 85.424 | 94.677 | 6,061,879,296 | 11,643,404,288 |

**Follow-up including downstream validation**

| Path | Acquisition s | Downstream s | Total median s (range) | CPU s | Read bytes | Write bytes | New raw allocation B |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| XZ + hash | 32.056 | 4.792 | 36.793 (36.578–45.316) | 87.523 | 1,862,254,592 | 4,507,172,864 | 4,502,409,216 |
| Decoded copy + hash | 32.280 | 13.542 | 45.785 (45.736–46.260) | 13.097 | 10,164,068,352 | 5,821,693,952 | 5,821,698,048 |
| Direct read-only | 16.180 | 4.618 | 20.792 (20.752–20.825) | 10.035 | 5,821,693,952 | 0 | 0 |
| Private hardlink | 16.248 | 4.612 | 20.860 (20.753–20.921) | 10.014 | 5,821,693,952 | 0 | 0 |

The follow-up staged the archive in 6.300 s. Filling the raw cache took 36.420 s and 91.638 CPU s, including 9.376 s of readback, and wrote 5,821,693,952 bytes. The copy's downstream hash incurred 4,342,366,208 attributed storage-read bytes at the median. Paired hardlink savings were 24.563, 15.657 and 15.933 s, with a median of 15.933 s (about 43%). Roughly three hits covered the fill at these medians.

## Device-mapper COW for non-seed variants

**Implemented, opt-in.** File copy uses `cp --reflink=auto --sparse=always`.
The alternative uses a read-only shrunk seed, private snapshot storage,
device preflight and exact-length streaming. It may fall back before an edit
only after successful cleanup. Failures after editing stop the attempt.
Failed teardown retains identity-bound state for recovery with the matching
frozen helper after the worker stops. The worker still requires 30 GiB free
before a non-seed variant. A single-variant build gains nothing here.

**Evidence.** One isolated ARM64 round on the 15,556,772,352-byte seed
measured 64.437 s for file-copy setup versus 0.035 s for snapshot setup
(excluding partition mapping), and incremental allocations of 13,767,491,584
and 94,208 bytes. Variant edits took 0.211 s and 0.103 s respectively.
A full-range snapshot hash took 32.716 s. Page cache was uncontrolled. The isolated worker and
failure fixtures exercised real SIGTERM, backing-store exhaustion and
guarded teardown recovery. The fresh multivariant run below established
correctness for its recipe.

**Next.** Pair current-recipe COW and file-copy runs from the same
preflighted seed, with streaming compression for both paths. Record total
time, physical I/O, peak allocation, mapper high-water mark and cleanup.
Verify geometry, embedded variant and provenance, unchanged seed, preflight
and independent artifact identities. Exercise pre-edit fallback and
post-edit failure on disposable resources, including late I/O and teardown
failure. Require no promotable partial candidate, no foreign resource
removal, and retry after owned resources are recovered. Keep 30 GiB
admission unless a separate decision establishes a bounded worst-case
overlay budget and fallback policy.

Single ARM64 prototype round, uncontrolled page cache. Setup excludes partition mapping; allocation excludes the shared seed, output and filesystem metadata. Full snapshot hashing took 32.716 s. These values do not establish peak allocation or end-to-end speedup.

| Operation | File copy | Device-mapper |
| --- | ---: | ---: |
| Setup | 64.437 s | 0.035 s |
| Variant edit | 0.211 s | 0.103 s |
| Incremental allocation | 13,767,491,584 B | 94,208 B |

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
is a point sample. Peak COW allocation and paired file-copy timing remain open. The worker
reported 144,203,890,688 free bytes at completion.

## PIMOD and package setup

**Profile before changing the recipe.** Six historical PIMOD stages ranged
from 11 min 06 s to 17 min 16 s, with a mean of 13 min 49 s. Their workload
and conditions varied. Use the existing APT diagnostics and time base copy
and growth, writeback, mounts, signed index retrieval, package download,
unpack and configuration, OCI and payload work, finalization and PiShrink.
Separate network, CPU and storage costs using matching package inputs.

The six observations were calculated from the first stage heartbeat and
the stage-end timestamp, counting repeated log lines once.

| Variant | PIMOD | Actions run |
| --- | ---: | --- |
| pib5edu | 13:50 | [51591396660](https://github.com/johnd0e/pib-image-builder/actions/runs/51591396660) |
| pib5edu | 14:58 | [51406746719](https://github.com/johnd0e/pib-image-builder/actions/runs/51406746719) |
| pib5edu | 11:39 | [51340964992](https://github.com/johnd0e/pib-image-builder/actions/runs/51340964992) |
| pib4edu | 17:16 | [51306610420](https://github.com/johnd0e/pib-image-builder/actions/runs/51306610420) |
| pib5edu | 14:06 | [51086037481](https://github.com/johnd0e/pib-image-builder/actions/runs/51086037481) |
| pib5advanced | 11:06 | [51077772400](https://github.com/johnd0e/pib-image-builder/actions/runs/51077772400) |

The v0.7.24 pib5edu run 51591396660 also recorded 135 s for PiShrink
and 118 s for Zstandard compression. These are individual stage durations.

Review repeated APT work, a cache or controlled mirror only if the measured
stage warrants it. A prepared layer is a separate unimplemented option.
It needs a key covering all relevant recipe and package inputs, preserved
signature checks, and exclusion of machine-specific and per-run state.

### PIMOD working copy feasibility

**Deferred.** PIMOD copies its source into a regular working file and
`PUMP 40G` grows the file and filesystem. Pinned PiShrink needs a regular
file and truncates it. The verified Base OS can be tested as a source for
a writable reflink only where the filesystem supports it.

An isolated synthetic ARM64 snapshot test reduced setup from 28.548 s to
0.034 s, with 8,192 scattered 4 KiB writes. Writes and fsync took 2.967 s
on the snapshot versus 0.113 s on sparse copy. A 128 MiB COW store nearly
filled and an 8 MiB store became invalid. The test excluded PIMOD, growth
and shrink. The setup saving alone is about 2% of the controlled build's
wall time, an illustrative ratio across different experiments.

A separate single-run prototype decoded the 15,556,772,352-byte published
seed to a private raw file in 57.1 s including flush, excluding the full
identity check. Snapshot setup took 0.035 s excluding partition mapping,
the variant edit 0.103 s and the full snapshot hash 32.716 s. Page cache
was uncontrolled. Retaining the seed consumes its allocation throughout
the retention period. On-demand reconstruction requires decode, verification,
temporary seed and overlay storage, and possibly a download.

Revisit if profiling shows working copy and growth costs large enough to
justify adapting the regular-file workflow. A mapper prototype would need
aligned zero-backed growth, verified geometry and a bounded writable store,
safe shrink or materialization, exact-length export, flush and guarded
cleanup. Include any materialization, independent preflight and recovery
cost before choosing an implementation.

Synthetic ARM64 pre-shrink comparison used 8,192 scattered 4 KiB writes. The 128 MiB mapper store reached 261056/262144 sectors; an 8 MiB store became invalid. Full digests matched and the private origin remained unchanged. One round, uncontrolled page cache, no PIMOD growth or shrink. The roughly 28.5 s setup saving is about 2% of the separate 24 min 23 s build, an illustrative ratio only.

| Lane | Setup s | Writes + fsync s | Full SHA-256 read s | Allocated B |
| --- | ---: | ---: | ---: | ---: |
| Sparse copy | 28.548 | 0.113 | 14.625 | 4,506,251,264 |
| Device-mapper | 0.034 | 2.967 | 12.537 | 133,660,672 |

## Validation, recovery and archive handling

**Keep independent validation.** `PIB_IMAGE_VALIDATE_METRICS=1` reports
logical bytes and elapsed time per input. Use it with host I/O counters to
profile finalization, preparation, privileged admission, the frozen worker,
fork validation, preflight, candidate recovery and publication separately.
Start with repeated reads of a stable descriptor within one process or
verification during a required copy. Cross-stage reuse requires trusted
evidence bound to the exact protected bytes and recipe across process
changes, cancellation and restart. A mutable receipt cannot authorize a
privileged skip. Exercise same-size corruption, substituted paths, old
frozen recipes and publication corruption before changing a boundary.

**Separate recovery correctness from sparse decoding.** The current seed
recovery can leave a partial raw file. When changing this path, first decode
to a temporary file, verify extracted length and digest and promote
atomically. Evaluate sparse recovery only if allocation limits are a
measured problem. Compare allocation, decode time and failure cleanup.

**Defer archive tuning.** Profile OCI and payload save, inspect, copy and
import before changing formats or retention. Preserve offline loading, tags,
digests and recovery. Ordinary Zstandard stays the compatibility baseline.
Revisit codec settings or seekable output for a demonstrated inspection, CPU
or storage need, and measure both encoded and decoded performance, artifact
size and Imager compatibility.

**Defer direct uploads and later variant reuse.** Direct compression to
storage would change local candidate validation, retry and publication.
Revisit if local staging is a demonstrated bottleneck and a private,
verifiable and resumable upload can preserve those guarantees. Building
another variant from an earlier seed needs an explicit compatibility
contract covering frozen provenance, retained seed identity, preflight,
lifetime and recovery. Revisit if repeated variant requests justify it.

## Rollout decisions

1. Qualify integrated Zstandard streaming and decide whether to enable it for
   newly prepared runs. Compare COW using the same compression path in both
   lanes before deciding its default independently.
2. Reopen XZ streaming, cache materialization, working-copy changes and
   validator read reduction when profiling or a topology change meets their
   stated conditions.
3. Evaluate the remaining deferred archive and recovery changes when the
   relevant constraints affect a build or recovery workflow.

Use the [local validation suites](portable-builder-validation.md) for affected
paths. On the shared ARM64 builder, schedule a separately authorized quiet
window, hold the build lock, use fresh run IDs and private caches and
unpublished outputs, and reserve headroom for cleanup. Record host, filesystem,
tool and frozen recipe versions. Verify staged and root-owned recipes match,
helpers are frozen with the run, and an older prepared run selects its own
snapshot. For acquisition changes, confirm offline build or fork after cache
eviction.

The source comparison used builder
174274f654689e5e9090b78b87a6a953533f4920 and SD pipeline
6a30a1b0ee117bbb68e41d82a0854eaf6f0e2beb. The latter's
[stream helper](https://github.com/pib-rocks/image-pipeline/blob/6a30a1b0ee117bbb68e41d82a0854eaf6f0e2beb/wsl/hash-image-stream.py)
and [checked shrink path](https://github.com/pib-rocks/image-pipeline/blob/6a30a1b0ee117bbb68e41d82a0854eaf6f0e2beb/wsl/build-pib-image.sh)
are references for adaptation. The builder's variant COW starts after shrink.
The [pinned PIMOD setup](https://github.com/Nature40/pimod/blob/27a294976825366e1faca7df03deea0cc0a5efe8/stages/10-setup.sh),
[PUMP stage](https://github.com/Nature40/pimod/blob/27a294976825366e1faca7df03deea0cc0a5efe8/stages/20-prepare.sh)
and [PiShrink](https://github.com/Drewsif/PiShrink/blob/a5f9463c01607ab07402c7e75c9cfd4bb3a0e886/pishrink.sh)
define the feasibility constraints.

For performance comparisons, alternate baseline and treatment for at least
three pairs using the same frozen inputs, tool pins and variant order. Use the
same preflighted seed or raw image for isolated stages. Separate persistent-cache
state from page-cache state, and fresh preparation from prepared-run build and
retry. Keep writeback, cleanup and equivalent integrity work inside both timed
paths. Record paired stage and total wall time, CPU, peak memory, physical I/O
and peak allocation. Capture COW high-water marks where applicable. Use the
existing stage and resource counters and record their measurement scope.

Require a gain beyond observed variation. The starting gate is at least 5%
median end-to-end improvement or 10% lower target-stage time, physical I/O or
peak allocation, with at most 5% end-to-end regression in the other tested cache
state. Use independent compressed and decoded length and SHA-256 checks and
private Imager verification before a rollout decision. Physical first boot
remains a release acceptance step on authorized hardware.

## Small-fixture evidence and measurement limits

These trials establish behavior and overhead on small inputs. They cannot
predict NVMe traffic or whole-build speed. Full-size results above take
precedence. All times below are seconds in execution order.

The 128 MiB trials used three alternating rounds, synthetic data and tmpfs.
ARM64 ran with nice 15 and a 120-second timeout. Zstandard used level 3,
two threads and a stream-size hint. XZ used two decoder threads. The cache
test used the same lock for both lanes. There was no fsync or physical I/O
accounting.

| Platform | Operation | Baseline | Stream |
| --- | --- | --- | --- |
| WSL x86_64 | Zstd and hashes | 0.258, 0.236, 0.249 | 0.250, 0.296, 0.248 |
| ARM64 | Zstd and hashes | 0.482, 0.534, 0.491 | 0.668, 0.583, 0.549 |
| WSL x86_64 | XZ and hash | 0.449, 0.442, 0.441 | 0.496, 0.458, 0.470 |
| ARM64 | XZ and hash | 0.902, 0.901, 0.907 | 0.807, 0.808, 0.810 |
| WSL x86_64 | Cache copy and hash | 0.213, 0.207, 0.225 | 0.236, 0.200, 0.186 |
| ARM64 | Cache copy and hash | 0.157, 0.162, 0.162 | 0.141, 0.143, 0.143 |

Decoded identities matched, truncated XZ was rejected, and corrupt cache
content did not replace the destination. Locked entries and partials were
retained while stale unlocked partials were removed.

The 256 MiB compression follow-up used level 3, two threads and a stream-size
hint. NVMe trials synchronized outputs and requested per-file input eviction.
Eviction was advisory. The streaming frame was three bytes larger and both
hashes verified. These short trials did not show a reliable ARM64 speedup.

| Environment | File baseline | Python stream | Native stream |
| --- | --- | --- | --- |
| WSL tmpfs | 0.593, 0.403, 0.451 | 0.510, 0.463, 0.557 | 0.333, 0.299, 0.315 |
| ARM64 tmpfs | 0.977, 0.969, 0.977 | 1.208, 1.075, 1.068 | 1.178, 1.154, 1.140 |
| ARM64 NVMe | 1.368, 1.387, 1.417 | 1.413, 1.383, 1.635 | 1.466, 1.447, 1.444 |

## Deferred output-format criteria

For seekable output, the proposed inspection gate is twice the cold random
read throughput, at most 5% larger artifacts and at most 5% slower sequential
decode. These are proposed limits, not measured results. Record the reader,
workload, frame settings and encoder version before testing. The SD reference
uses 8 MiB frames at level 3. Check seek tables, content sizes, supported Imager
versions, write/verify and authorized Pi 4/Pi 5 boot and expansion.

Direct upload would need backpressure, resumable transfer, private staging,
remote size/digest verification and atomic manifest publication after storage
acknowledgement. Retain the seed until acknowledgement. Later variant reuse
would need a new frozen lock if the variant was absent from the original
allowlist. Check source, recipe, profile and input identities, preserve the
original artifact and lock, and budget reconstruction, verification, download
and concurrent retention. Use a fresh build if no compatible source remains.
