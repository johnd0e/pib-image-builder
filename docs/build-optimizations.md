# Build optimizations

This guide summarizes the current behavior and rollout limits. The
[optimization assessment](build-optimization-assessment.md) records measurements and gates.
Cache and source decisions are described below.

## Streaming hashes

The locked variant worker can hash the raw and compressed streams during
Zstandard compression. Base OS acquisition can hash decoded XZ bytes while
writing the temporary image, bounded by the official extracted size.
Both modes are enabled by default in `recipe/pib-stream-hash-policy`.
The setting is frozen with each new prepared recipe. Enable each mode only
after its own ARM64 performance, failure recovery and compatibility checks.
Existing prepared runs keep their original recipe.

The stream results remain provisional until the pipeline exits successfully
and the stored length is checked. The Base OS image also requires the official
raw SHA-256. Independent publication and Imager checks remain in place.
The local fixture results and outstanding gates are recorded in the assessment.

## Docker import and OCI cache

The GHCR helper imports under a unique temporary tag. It checks the
`docker load` exit status and scans combined output for known unpack and
content-digest errors before tagging the selected reference. It removes its
temporary tag after the attempt. The caller still checks the platform and
saved archive identities.

Output matching cannot detect every possible daemon failure. The operator
accepts this limitation for shared OCI cache hits. A regular file with
matching size and recorded digest metadata is reused without a full hash
read. New and resumed blobs retain full digest verification. On rejected
import, the helper invalidates identified unchanged hits under their object
locks. If no digest can be identified, it invalidates unchanged hits from
that attempt. A later preparation downloads them again. Concurrently
changed objects are preserved. A foreign-platform import can report success
without unpacking the layers. The [Docker fixture notes](portable-builder-validation.md#ghcr-docker-load-and-corruption-fixtures-2026-12-25)
record the native-platform and cross-platform observations.

## Base OS cache and source resolution

New preparations resolve the live official catalog and GHCR tags. A source
resolution failure stops preparation. Prepared runs use their frozen inputs.
Base OS downloads can reuse an archive by the official extracted digest when
the catalog omits a compressed digest. The recipe records whether the
compressed digest was observed during this preparation or retrieved from
historical cache metadata. The catalog URL and archive source are recorded
separately. The decoded image is checked against the official raw digest and
size. A confirmed invalid historical archive is invalidated under its locks
and downloaded once more. A historical Base OS hit with a different expected compressed size is a cache miss. Filesystem failures stop preparation.

Small installers and signing keys remain live downloads. There is no generic stale-source fallback. Model cache policy remains unchanged. Existing installer checks apply.
Independent model cache-hit hash passes are outside the accepted scope.

## Other optimization boundaries

Device-mapper COW has an isolated ARM64 prototype and a guarded worker
implementation. COW is enabled by default with a guarded file-copy fallback. Device ownership,
capacity and teardown are guarded by the worker. Controlled multivariant
correctness acceptance passed. Paired performance comparison and a default
decision remain open. See the guarded device-mapper section below.

PIMOD working copies have a separate
[feasibility assessment](build-optimization-assessment.md#pimod-working-copy-feasibility)
for the pre-shrink seed build. Decoded Base OS caching, reflink
materialization, validator read reduction, sparse seed recovery and codec
tuning remain subject to the
[implementation and rollout gates](build-optimization-assessment.md#rollout-decisions).

## Guarded device-mapper variants

The new recipe includes an opt-in COW worker for non-seed variants.
`cow_variants=1` enables the guarded COW lane. The worker uses a
read-only seed loop, a private sparse COW store, UUID-identified mappings and
a private mount namespace. It edits and flushes the variant, runs the
read-only device preflight, then streams the exact device length through the
hash and Zstandard pipeline. It checks mapper health before returning the
provisional output. The caller promotes only complete, validated output.

A setup failure before editing may fall back to file copying after successful
cleanup. Failures after editing stop the attempt. Cleanup checks mapping and
loop identities and proceeds in dependency order. A failed cleanup retains
the private `.cow-<token>-*` directory. After the worker has stopped, an
operator can run the matching frozen helper as root with
`python3 pib-cow-variant.py recover <absolute-cow-directory>`. Recovery takes
the image-build lock exclusively and checks resource identities. Unrecorded
loops or changed identities require manual inspection.

Local mocks and isolated ARM64 fixtures cover device preflight, compressed
and decoded identities, seed preservation, interruption, ENOSPC and guarded
cleanup. WSL covered setup-failure cleanup and lacks the working snapshot
target needed for end-to-end acceptance. Schedule any new controlled
build in an authorized quiet window using a fresh run ID, reserved headroom
and unpublished candidates.

## Controlled COW acceptance

The fresh ARM64 pib5edu/pib4edu build and independent artifact verification
passed on 2026-12-25. The private test recipe enabled COW for the non-seed
variant and left the default unchanged. The run did not publish images or
verify hardware first boot. See the [acceptance record](build-optimization-assessment.md#controlled-arm64-multivariant-acceptance--2026-12-25)
for timings, hashes and limits. A single run does not establish a speedup.

## Cache materialization

Generic download-cache hits verify while copying to a private temporary
destination and promote it only after the digest and optional size match.
Base OS historical archive hits retain their existing verification flow.
Prepared-run forks use hard links for input trees, and the variant file-copy
fallback requests reflinks with automatic copy fallback. The builder ext4
filesystem did not support reflinks in the recorded probe.

A decoded Base OS cache is a candidate for guarded evaluation because
the base changes infrequently. It would require verified immutable objects,
bounded retention and independent run inputs. See the optimization assessment
for the proposed design and cost limits. An opt-in prototype is implemented and remains disabled by default.

The decoded-cache prototype tries FICLONE and falls back to a verified
copy. Both paths verify the resulting raw identity before promotion. It
adds a cache namespace covered by inspection and pruning. The existing
compressed archive path remains in use. Set `decoded_base_cache=0` for
new preparations to return to the XZ path. Optional validator timing is
available through `PIB_IMAGE_VALIDATE_METRICS=1`. No validation boundary
has been removed. See the [assessment](build-optimization-assessment.md) for limitations
and remaining ARM64 acceptance.

## Revisit criteria

Require a gain beyond observed variation using paired runs with the same inputs and tool pins. The starting gate is 5% median end-to-end improvement or 10% lower target-stage time, physical I/O or peak allocation, with at most 5% end-to-end regression in the other tested cache state. Include writeback, cleanup, retained storage and equivalent verification.

Keep independent validation and provenance. Review recovery and frozen-run consumers before retiring an optional path. Changes to privileged host setup or defaults need separate acceptance. The assessment records deferred options and measurement limits.

For Zstandard, retire the duplicate producer hash path only after integrated
acceptance and a rollback decision. For XZ, consider removing the extra mode
if full preparation shows no material gain. For non-seed COW, consider the
simpler copy-only path if paired peak-space and time measurements miss the
gate. These are review conditions for future decisions.
