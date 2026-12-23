# Build and publish PIB images

Pull requests run the GitHub-hosted validation job only; image builds run on stable version tag pushes and manual dispatch on the default branch.

Input preparation and image building run in separate Actions jobs with independent time limits. Each run has its own concurrency key.

Pushing a stable `vX.Y.Z` tag triggers the automatic `pib4edu,pib5edu` build. Push it after the matching backend and Cerebra tags are available. The workflow reuses the run selected by `$version.run` or, if absent, `$version.prepared.run`. With neither marker, it prepares the inputs and records `$version.prepared.run`. It records `$version.run` after the build passes. The runner publishes the verified candidate to the Imager catalog and creates the manifest with the direct image download link. A separate GitHub-hosted job creates the GitHub Release if needed and uploads the manifest.

The manifest has a fixed name for each variant and version, for example `pib5edu-vX.Y.Z.rpi-imager-manifest` or `pib-multi-vX.Y.Z.rpi-imager-manifest` when it contains multiple variants. The publisher preserves release metadata and existing assets. An upload fails if the target name is already in use unless explicit replacement is enabled. The publisher verifies the selected variants and the uploaded asset size and SHA-256.

Manual dispatch can build directly from a prepared `run_id`, prepare inputs from a supplied `version`, or fork a prepared `fork_run_id` into a fresh immutable run before building. Use the fork option to retry a build with the same verified inputs after correcting a recipe or runner issue; inputs and source trees are hard-linked within the configured run storage, so the fork does not download or duplicate those large files. The requested variant must be present in the source run's locked variant set. Choose any supported variant (`pib4advanced`, `pib4edu`, `pib5advanced`, `pib5edu`, `pib5museum`, or `all`). Each successful manual build is published to the Imager catalog and gets one standard manifest with direct LAN image links. The optional GitHub manifest upload targets an already-existing matching release; dispatch does not create a release or rewrite its description. Preparation/fork and build are separate six-hour jobs and stream their logs into Actions.

The default release and manual selection is `pib4edu,pib5edu`. A selected
set is published as one catalog snapshot and one manifest. The current LAN
catalog is replaced on publication; versioned run URLs remain available while
their candidates are retained. Independent runs do not automatically merge.

## Use the Imager manifest

The full image exceeds GitHub's release asset size limit. GitHub hosts the
manifest, and the always-on build host serves the image independently of
Actions. Open the manifest in Raspberry Pi Imager 2.x from the build host's
LAN to download the image and use Imager customization. The manifest contains
the direct download URL, compressed and extracted sizes and SHA-256 values,
the variant name and preflight result. Run provenance and pinned source revisions are recorded in the candidate local `.manifest.json` sidecar.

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
GitHub-hosted validation. The ARM64 build job has `contents: read` and transfers only the manifest as an
Actions artifact. The separate GitHub-hosted `publish` job has `contents: write`
and attaches it to the release. The image remains on the build host.

By default, publication uses the automatically issued `GITHUB_TOKEN` for this
repository. No personal access token or manual secret is required. If a separate
credential is necessary, create the `pib-release-publish` environment under
Repository Settings > Environments and add an environment secret named
`PIB_RELEASE_TOKEN`. Use a fine-grained token restricted to the target repository
with Contents read/write permission. The publisher uses that secret when set
and otherwise uses the automatic token. Configure expiration and rotation for
any separately managed token. Do not put its value in workflow inputs or Git.

The automatic token also requires repository or organization policy to permit
Contents write for the publishing job. Environment protection rules can require
approval before the job receives its credentials. The manifest artifact is
available to signed-in users with repository read access before release approval.
Approval controls release publication, not access to the workflow artifact.

The manifest artifact is retained for 30 days. Repository or organization
retention limits must permit this duration. To transfer artifacts, the runner
needs outbound HTTPS access to `results-receiver.actions.githubusercontent.com`
and `*.blob.core.windows.net`. See the
[GitHub runner network requirements](https://docs.github.com/en/actions/reference/runners/self-hosted-runners#communication).

Do not commit generated images, prepared inputs or credentials. See the [dependency lifecycle policy](dependency-lifecycle-policy.md) and [build backlog](backlog.md) for component selection and planned work.

## Publish existing images

Use **Actions → Publish existing images → Run workflow** on the default branch.
Enter the stable version, such as `v0.7.24`. The default variants are
`pib5edu,pib5advanced`; change the comma-separated list as needed. If more
than one published run matches a variant and version, supply the matching
immutable run IDs in `run_ids` to select them explicitly.

The workflow exports manifests from the worker's existing publication index
and verifies the recorded build status, provenance, image size and identities
under the publication lock. It does not rebuild or reread the large image files.
It relies on the worker preserving the verified candidates. A separate
GitHub-hosted job creates the release when absent and uploads the manifests.
For a new tag, the release points to the workflow's default-branch commit.
Existing release metadata and unrelated assets are preserved. An identical asset is accepted; a different asset with the same name requires explicit replacement through the build workflow.

From a shell with an authenticated GitHub CLI:

```bash
gh workflow run publish-existing-images.yml --repo OWNER/REPO --ref main \
  -f version=v0.7.24 -f variants=pib4edu,pib5edu -f combined=true
```

The publishing job uses the repository's automatic token with Contents write
permission. The worker receives read access only. The existing LAN service
continues to serve the image bytes. This workflow exports a release manifest and does not change the current LAN catalog. Verify that every requested variant is present in the release asset after publication.


## Publish a combined LAN catalog from separate runs

Normal publication replaces the current LAN catalog with the selected run.
To explicitly select images from separate published runs of the same stable
version, refresh the staged recipe and restart `pib-e2-image-http.service` with the updated code before running the command on the builder account. The command refuses an older running service:

```bash
stage="$(python3 scripts/host-settings.py get stage_root)"
python3 "$stage/recipe/pib-e2-ci-image-http-server" publish-combined \
  --version vX.Y.Z --runs RUN_ID_4,RUN_ID_5 --variants pib4edu,pib5edu
```

The command validates the published candidates and checks their HTTP sizes
before atomically switching the current catalog. It preserves the original
versioned image URLs and copies no images. Ambiguous or unused run IDs fail
without changing the catalog. A later normal publication replaces the combined
catalog. To restore a retained catalog, republish its original run or repeat the
combined command with its source run IDs. Cleanup preserves all active source
runs. Once replaced, a source may be removed by cleanup.

Verify `/os-list.json` and both image URLs from the LAN. Publish the GitHub
Release separately with **Publish existing images** and `combined=true`.
