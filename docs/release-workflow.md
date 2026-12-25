# Build and publish PIB images

The separate Repository CI runs automated checks on pull requests and pushes
to main. The target release workflow is exercised here by stable tag pushes or
manual dispatch from the default branch. It uses the self-hosted builder and
can publish a release, so test tags have real publication effects.

## Manual builds

Use [`scripts/dispatch-build.sh`](../scripts/dispatch-build.sh) from a
checkout with an authenticated GitHub CLI. It resolves the repository's
default branch. For example, to prepare and build one variant:

```bash
bash scripts/dispatch-build.sh --repo OWNER/REPOSITORY \
  --version vX.Y.Z --variant pib5edu
```

Choose one input source. Use `--version` for a stable version with matching
backend and Cerebra tags, `--run-id` for an existing prepared run, or
`--fork-run-id` for a new immutable run that reuses a prepared run's inputs.
Use `--variants` (or `--variant`) to select a comma-separated set from
`pib4advanced`, `pib4edu`, `pib5advanced`, `pib5edu` and `pib5museum`. The
default set is `pib4edu,pib5edu`. For a fresh version, `all` prepares and
builds all supported variants. For a prepared or forked run, `all` uses its
locked variants.

A successful build publishes to the LAN and generates one Imager manifest.
For upload to an existing GitHub Release with the same stable tag, add
`--publish-manifest`. An identical existing asset is accepted. If the
existing asset differs and replacement is intended, add `--replace-manifest`
along with `--publish-manifest`. Use
[existing-image publication](#publish-existing-images) when images are
already built and a release must be created.

Open the release workflow run to follow preparation, build and the
requested publication. Check each variant's passing build status, preflight
and image identity. Input preparation and build use separate six-hour jobs
and per-run concurrency groups. See [runner operations](runner-operations.md)
for detached worker state and retry behavior.

## Stable tag builds

Push the builder's stable `vX.Y.Z` tag after the matching backend and
Cerebra tags are available. The workflow builds `pib4edu,pib5edu`. It reuses
the immutable run selected by `$version.run` or, if absent,
`$version.prepared.run`. With neither marker, it prepares inputs and records
`$version.prepared.run`. It records `$version.run` after a passing build.
The runner publishes the candidates to the LAN catalog and transfers the
manifest to a GitHub-hosted job. That job creates the GitHub Release if
needed and uploads the manifest with the build's direct LAN image URLs.

## Work with immutable runs

Run preparation from the trusted checkout on the host as the configured
build account. Use `resume` for incomplete input preparation and `fork`
to create a new run after a terminal build failure or a recipe change.
Interactive preparation, resume and fork use tmux.

```bash
bash scripts/prepare-run.sh prepare --version vX.Y.Z --variant pib4edu,pib5edu
bash scripts/prepare-run.sh resume RUN_ID
bash scripts/prepare-run.sh fork RUN_ID
bash scripts/build-image.sh RUN_ID pib5edu
```

Use `--all` to prepare every supported variant or `--direct-llm` for that
frozen profile. Record the prepared or forked run ID from the terminal.
A fork hard-links inputs and source trees within the same storage and
freezes the staged recipe. Select variants present in the run's build lock.

`prepare-run.sh` renders the local checkout into the writable stage under
the recipe-stage and shared image-build locks. It refuses to replace the
recipe while a preparation, fork or variant tmux session is active.
`prepare-run.sh stage` stages the checkout with no worker. After recipe
changes, drain workers and have an administrator
[refresh the trusted snapshot](host-setup.md#refresh-the-installed-ci-helpers)
from the trusted checkout before preparing or forking. Staging neither fetches
upstream revisions nor installs privileged code.

To select a manually prepared run for the stable tag, wait for
`PIB_IMAGE_INPUT_PREPARATION_PASS` with the requested version and both release
variants, then record it as the build account:

```bash
stage="$(python3 scripts/host-settings.py get stage_root)"
bash "$stage/recipe/pib-mark-release-prepared" RUN_ID
```

The helper refuses to replace an existing prepared marker. Use a manual
`fork_run_id` dispatch to build a new run while keeping the tag markers.
A tag-workflow retry can keep selecting a run with a terminal failure.

## Use the Imager manifest

For an ordinary manual dispatch, get `IMAGER_RUN_MANIFEST_URL` from
**Publish verified image for Imager**. It points to the catalog for that
specific run. `IMAGER_OS_MANIFEST_URL` points to the current catalog, which
changes on the next publication. From the builder's LAN, open the desired
catalog in Raspberry Pi Imager 2.x with `rpi-imager --repo URL` and verify
the selected entries and their direct image URLs.
[Raspberry Pi Imager options](https://github.com/raspberrypi/rpi-imager#custom-repository)

The **Create the Raspberry Pi Imager manifest** step prints
`PIB_RELEASE_MANIFEST` with the generated file path in the self-hosted
runner's `RUNNER_TEMP`. A manual build with `publish_manifest=false` leaves
it there and skips artifact transfer and GitHub Release upload. Use the
LAN catalog, or retrieve the generated file from the host if needed.

For a stable tag build or a manual dispatch with `publish_manifest=true`,
look for the `pib-imager-manifest` Actions artifact and the
`.rpi-imager-manifest` asset on the matching GitHub Release. Use the
downloaded manifest as a custom repository file in Imager 2.x while
connected to the builder's LAN. GitHub hosts the manifest and the always-on
build host serves the image. Verify the actual release asset when release
publication is requested.

The manifest includes the variant entries and direct URLs, compressed and
extracted sizes and SHA-256 values, and the `cloudinit-rpi` customization
format. Check the matching candidate's local `.manifest.json` sidecar for
passed preflight and pinned source revisions. Manifest generation verifies
the compressed image against build status and its checksum sidecar. When
extracted-image identity is missing, it streams the image through `zstd`
and logs `RAW_IDENTITY_RECONSTRUCT_PASS`. For physical boot verification,
see [first boot](first-boot.md).

## Publish a run to the LAN

Each successful workflow build publishes its selected candidates before
generating the manifest. To publish an already built run directly, use the
[healthy LAN service](host-setup.md#always-on-imager-lan-service) and run as
the build account:

```bash
stage="$(python3 scripts/host-settings.py get stage_root)"
python3 "$stage/recipe/pib-image-http-server" publish RUN_ID pib5edu
```

Publishing replaces the current LAN catalog with the selected set.
Versioned catalogs remain available while their candidates are retained.
Re-publishing the same run can refresh catalog text when its candidate
identity is unchanged. Choose `all` for all variants in the locked run
when they have all passed. A changed candidate identity requires a new
run. Independent runs do not automatically merge.

To generate a portable manifest file outside Actions after publication,
use the LAN origin from `IMAGER_OS_MANIFEST_URL` without `/os-list.json`:

```bash
PIB_IMAGE_IMAGER_BASE_URL='http://BUILDER_LAN_IP:8765' \
  python3 scripts/create-release-manifest.py RUN_ID pib5edu
```

The generator prints the file path. Copy it to an Imager 2.x workstation
on the LAN, open it as a custom repository and verify the image URL.

## Publication security

Restrict release tags and self-hosted runner access to trusted maintainers
and workflow code. Keep prepared inputs, images and credentials off Git.
The self-hosted jobs use `contents: read`. The build job uses the
`pib-image-builder` environment. Release upload in both workflows runs in
a separate GitHub-hosted job with `contents: write` and the
`pib-release-publish` environment. Configure protection rules there when
release approval is required.

The build workflow uses the automatic repository token unless the
`pib-release-publish` environment supplies `PIB_RELEASE_TOKEN`. If a
separate credential is required, use a fine-grained token limited to the
target repository with Contents read/write permission. Keep the token in
the environment secret, and configure its expiration and rotation.
**Publish existing images** uses the automatic repository token. Its
publishing job requires repository or organization policy to permit
Contents write. The build workflow also needs that permission when it
uses the automatic token.

Only the manifests are transferred as Actions artifacts. Users with
repository read access can download those artifacts before release approval.
Build manifests transferred for release have 30-day artifact retention.
Existing-image export artifacts have seven-day retention. Artifact
transfer requires outbound HTTPS to the endpoints in the
[GitHub runner network requirements](https://docs.github.com/en/actions/reference/runners/self-hosted-runners#communication).

## Publish existing images

Use **Actions → Publish existing images → Run workflow** on the default
branch. Enter the stable version and the variants, which default to
`pib5edu,pib5advanced`. Set `combined=true` for one manifest containing
the selection. The default emits a separate file for each variant. When
multiple published runs match, pass the exact comma-separated immutable
`run_ids` that contain the requested candidates.

```bash
gh workflow run publish-existing-images.yml --repo OWNER/REPO --ref main \
  -f version=v0.7.24 -f variants=pib4edu,pib5edu -f combined=true
```

Replace `main` with the actual default branch for repositories that use
another name. The self-hosted job exports manifests from the publication
index under the publication lock. It verifies recorded build status,
provenance, image sizes and identities without rebuilding or rehashing
the large images. The separate publishing job creates the release if
absent. If it creates the tag, it points at the workflow's default-branch
commit. The LAN service continues serving the existing image URLs and the
current LAN catalog remains as it was.

The build workflows and the existing-image workflow preserve existing
release metadata and unrelated assets. Asset names are
`VARIANT-vX.Y.Z.rpi-imager-manifest` for one variant and
`pib-multi-vX.Y.Z.rpi-imager-manifest` for a set. An identical asset is
accepted. A differing asset with the same name requires explicit
replacement through the manual build workflow. Verify the uploaded
asset's size, SHA-256 and entries for the requested variants.

## Publish a combined LAN catalog from separate runs

To combine separately published runs for the same stable version, first
[stage and restart the LAN service](host-setup.md#always-on-imager-lan-service)
if it is running older catalog code. Then run as the build account:

```bash
stage="$(python3 scripts/host-settings.py get stage_root)"
python3 "$stage/recipe/pib-image-http-server" publish-combined \
  --version vX.Y.Z --runs RUN_ID_4,RUN_ID_5 --variants pib4edu,pib5edu
```

The command validates the published candidates and their HTTP sizes, then
switches the current catalog atomically. It preserves the original
versioned image URLs. Ambiguous or unused run IDs fail before the switch.
Check `/os-list.json` and each image URL from the LAN. A later normal
publication replaces the combined catalog. To restore it while the
candidates are retained, repeat the combined command with its source run
IDs. Cleanup preserves active source runs and may remove inactive ones.

For a combined GitHub Release asset, use
[existing-image publication](#publish-existing-images) with `combined=true`
and verify the release separately.
