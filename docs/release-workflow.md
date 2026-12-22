# Build and publish PIB images

Pull requests run the GitHub-hosted validation job only; image builds run on stable version tag pushes and manual dispatch on the default branch.

Input preparation and image building run in separate Actions jobs with independent time limits. Each run has its own concurrency key.

Pushing a stable `vX.Y.Z` tag triggers the automatic `pib5edu` build. Push it after the matching backend and Cerebra tags are available. The workflow reuses the run selected by `$version.run` or, if absent, `$version.prepared.run`. With neither marker, it prepares the inputs and records `$version.prepared.run`. It records `$version.run` after the build passes. The runner publishes the verified candidate to the Imager LAN catalog, creates the manifest with the direct LAN download link, and creates the GitHub Release if needed before uploading the asset.

The manifest has a fixed name for each variant and version, for example `pib5edu-vX.Y.Z.rpi-imager-manifest` or `pib-multi-vX.Y.Z.rpi-imager-manifest` for `all`. The publisher preserves release metadata and existing assets. An upload fails if the target name is already in use.

Manual dispatch can build directly from a prepared `run_id`, prepare inputs from a supplied `version`, or fork a prepared `fork_run_id` into a fresh immutable run before building. Use the fork option to retry a build with the same verified inputs after correcting a recipe or runner issue; inputs and source trees are hard-linked within the configured run storage, so the fork does not download or duplicate those large files. The requested variant must be present in the source run's locked variant set. Choose any supported variant (`pib4advanced`, `pib4edu`, `pib5advanced`, `pib5edu`, `pib5museum`, or `all`). Each successful manual build is published to the Imager catalog and gets one standard manifest with direct LAN image links. The optional GitHub manifest upload targets an already-existing matching release; dispatch does not create a release or rewrite its description. Preparation/fork and build are separate six-hour jobs and stream their logs into Actions.

The one-variant release default is a deliberate current setting. The Imager manifest supports multiple `os_list` entries, so the release selector can expand later without introducing one manifest per variant.

## Use the Imager manifest

The full image exceeds GitHub's release asset size limit. GitHub hosts the
manifest, and the always-on build host serves the image independently of
Actions. Open the manifest in Raspberry Pi Imager 2.x from the build host's
LAN to download the image and use Imager customization. The manifest contains
the direct download URL, compressed and extracted sizes and SHA-256 values,
the variant, run and workflow, pinned source revisions, and preflight result.

Manifest generation checks the compressed artifact against its build status
and checksum sidecar. When extracted-image identity is missing from provenance,
it calculates that identity by streaming the image through `zstd` without loading the full image into memory.

See the [LAN service guide](host-setup.md#always-on-imager-lan-service) for
catalog access and local publication. Use the
[workflow skill](../skills/pib-image-builder-workflow/SKILL.md) to dispatch and
monitor builds, or the [runner guide](runner-operations.md) for runner setup
and recovery.

## Publication security

Restrict release tag publication and host access to authorized operators.
Keep prepared inputs and generated images on the build host, and keep runner
tokens and other credentials out of Git and logs. Fork pull requests use
GitHub-hosted validation. The release publication job needs `contents: write`
to attach the Imager manifest.

Do not commit generated images, prepared inputs or credentials. See the [dependency lifecycle policy](dependency-lifecycle-policy.md) and [build backlog](backlog.md) for component selection and planned work.
