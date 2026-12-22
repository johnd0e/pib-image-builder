# PIB Image Builder

Reproducible, on-demand Raspberry Pi image builds on a self-hosted Linux runner. This repository contains the operator scripts, tag-triggered GitHub Actions workflow, release-manifest tooling, and an agent skill for setting up or moving a runner.

## What this repository does

- On a new `vX.Y.Z` Git tag, asks a compatible, already-prepared PIB build host to build the configured default variant (`pib5edu`).
- Verifies the image against the prepared run status and provenance, then creates the matching GitHub Release if needed and uploads one Raspberry Pi Imager `.rpi-imager-manifest` asset.
- Leaves the release title and description untouched. The Imager manifest records the direct image URL, compressed and extracted sizes and SHA-256 values, device variant, build run, workflow URL, source revisions, and preflight result.
- Allows an operator to start a build for any supported variant or `all` from **Actions → PIB image builder → Run workflow**.

GitHub Releases cannot host the full multi-gigabyte image used here. Download the `.rpi-imager-manifest` asset from the release and open it in Raspberry Pi Imager 2.x. It is a standard Imager manifest with a direct image URL and integrity metadata, so Imager can fetch the image from the always-on Pi service and show its customization wizard. The image URL works only on the build host's LAN; the manifest does not make the image publicly downloadable from GitHub. The service stays active independently of GitHub Actions. See [the host guide](docs/host-setup.md#always-on-imager-lan-service).

The Imager manifest includes compressed and extracted image sizes and SHA-256 values. If an older candidate's provenance lacks the extracted-image identity, manifest creation streams the image through `zstd` to calculate it; it does not load the full image into memory. The compressed image is independently checked against its build status and checksum sidecar.

## Deploy a builder

Start with the [first deployment guide](docs/deploy-builder.md) to prepare a new ARM64 host, run the preflight, and produce an image locally or through GitHub Actions.

## Host requirements

The Actions runner registration scripts support Linux x86-64 and ARM64. The **PIB image build** currently requires the prepared ARM64 Linux build environment and the PIB E2 recipe: Docker, QEMU/binfmt, loop devices, `kpartx`, PIMOD, PiShrink, the immutable run inputs and the guarded privilege wrapper. The build workflow uses the non-root account selected during host bootstrap. The current recipe requires ARM64 Debian or Raspberry Pi OS trixie and supported local storage. See [the host guide](docs/host-setup.md).

After bootstrapping or changing the host tools, verify them with the documented root-level [build-host health check](docs/host-setup.md#verify-the-build-host); do not run the root-only checker directly as the build account.

The installation image ships pinned Docker images in a local archive and imports
them offline on first boot. See [the first-boot operator guide](docs/first-boot.md) for storage needs,
retry behavior, and recovery limits.

On a Pi booted from a built image, inspect first-boot status with
`bash scripts/inspect-image-first-boot.sh --lines 80` from a checkout.
The helper only reads state; some logs require elevated access.

The workflow uses a dedicated label (`pib-e2-image-builder`) so it does not consume the existing `pib-image` runner registration. The second runner must use a separate installation directory and separate systemd unit. Never configure a second runner into the existing runner directory. The cloned repository supplies the recipe in `$GITHUB_WORKSPACE/recipe`; prepared inputs remain on configured host storage and the guarded wrapper is installed under `/usr/local/sbin`.

When a repository update changes installed root-owned CI helpers or the shared build-lock rule, refresh them with [`scripts/update-pib-e2-host-helpers.sh`](scripts/update-pib-e2-host-helpers.sh) as documented in [the host setup guide](docs/host-setup.md#refresh-the-installed-ci-helpers). The workflow compares installed helpers with its checkout before downloading build inputs, so a stale host fails fast.

Each workflow resolves and validates the requested variant before host maintenance. If a manual dispatch supplies comma-separated `cleanup_failed_raw_run_ids` with a new version or prepared-run fork, the preflight verifies a fork source first, then runs only the narrowly scoped raw cleanup; cleanup has no arbitrary free-space floor and does not depend on Docker or the Imager service. The full 100 GiB runner check must pass after cleanup and before downloads. Cleanup removes only raw files from verified failed `seed_image_preflight` or `pimod_build` runs with no candidate output, active process, or loop attachment. Existing inputs, logs, and candidate directories are preserved; any refused cleanup stops the job. See [the host setup guide](docs/host-setup.md#recover-space-from-failed-build-runs).

## Add a second runner

On the compatible Linux host, as the account that will own the runner:

```bash
./scripts/register-runner.sh \
  --url https://github.com/OWNER/REPOSITORY \
  --name pib-image-builder-demo \
  --labels pib-e2-image-builder
```

The script downloads the official runner for the host architecture, checks its published SHA-256, and prompts GitHub's `config.sh` interactively for the short-lived registration token. In the target repository, open **Settings → Actions → Runners → New self-hosted runner** and select **Linux → ARM64** to follow the matching setup instructions. Use the temporary token shown for that repository only at the prompt; do not paste it into chat or a command. The script never accepts a token as a command-line argument. It creates a new runner directory and systemd service without removing or changing any other runner.

## Move an existing runner

To move an existing installation to another repository, group, name, or labels, run:

```bash
./scripts/transfer-runner.sh \
  --directory "$HOME/actions-runner" \
  --url https://github.com/NEW_OWNER/NEW_REPOSITORY \
  --name NEW_RUNNER_NAME \
  --labels pib-e2-image-builder
```

This is a destructive registration change: it stops and uninstalls that directory's service, removes its current GitHub registration, then registers and starts the new one. It asks for an exact confirmation before removing anything. The removal token is read without echo and passed briefly to the official `config.sh --token` interface because GitHub's removal command has no stdin token option; the registration token is entered at the configuration prompt. Neither token is written to a file or log. It does not touch other runner directories. If registration fails after removal, the old registration is gone; follow the recovery instructions in [the runner guide](docs/runner-operations.md).

## Release workflow

Pull requests run the GitHub-hosted validation job only; image builds run on stable version tag pushes and manual dispatch on the default branch.

Input preparation and image building run in separate Actions jobs with independent time limits. Each run has its own concurrency key.

Pushing a stable `vX.Y.Z` tag triggers the automatic `pib5edu` build. Push it after the matching backend and Cerebra tags are available. The workflow reuses the run selected by `$version.run` or, if absent, `$version.prepared.run`. With neither marker, it prepares the inputs and records `$version.prepared.run`. It records `$version.run` after the build passes. The runner publishes the verified candidate to the Imager LAN catalog, creates the manifest with the direct LAN download link, and creates the GitHub Release if needed before uploading the asset.

The manifest has a fixed name for each variant and version, for example `pib5edu-vX.Y.Z.rpi-imager-manifest` or `pib-multi-vX.Y.Z.rpi-imager-manifest` for `all`. The publisher preserves release metadata and existing assets. An upload fails if the target name is already in use.

Manual dispatch can build directly from a prepared `run_id`, prepare inputs from a supplied `version`, or fork a prepared `fork_run_id` into a fresh immutable run before building. Use the fork option to retry a build with the same verified inputs after correcting a recipe or runner issue; inputs and source trees are hard-linked within the configured run storage, so the fork does not download or duplicate those large files. The requested variant must be present in the source run's locked variant set. Choose any supported variant (`pib4advanced`, `pib4edu`, `pib5advanced`, `pib5edu`, `pib5museum`, or `all`). Each successful manual build is published to the Imager catalog and gets one standard manifest with direct LAN image links. The optional GitHub manifest upload targets an already-existing matching release; dispatch does not create a release or rewrite its description. Preparation/fork and build are separate six-hour jobs and stream their logs into Actions.

The one-variant release default is a deliberate current setting. The Imager manifest supports multiple `os_list` entries, so the release selector can expand later without introducing one manifest per variant.

## Agent setup guidance

See [portable host setup and shared cache](docs/portable-builder.md) for account discovery, storage settings, migration and cache maintenance. Local verification limits are recorded in [validation](docs/portable-builder-validation.md).

See [`skills/pib-image-builder-runner/SKILL.md`](skills/pib-image-builder-runner/SKILL.md) for the agent workflow. It requires the agent to verify the machine, use a visible terminal for interactive tokens and sudo prompts, preserve logs, avoid duplicate runner registrations, and report verified state rather than assuming a process launch succeeded.

For API-first manual builds and run monitoring, see [`skills/pib-image-builder-workflow/SKILL.md`](skills/pib-image-builder-workflow/SKILL.md). The parameterized [`scripts/dispatch-build.sh`](scripts/dispatch-build.sh) starts a build from a version, prepared run, or forked prepared run without exposing a GitHub token.

## Security

- Never run self-hosted jobs for `pull_request` from untrusted forks.
- Keep runner registration and removal tokens out of saved scripts, logs, chat, and repository secrets. The transfer helper must pass GitHub's short-lived removal token through the official `config.sh --token` argument; that token may briefly be visible in the host process list while removal runs.
- The release workflow needs only `contents: write` to upload the manifest asset. It does not need to modify release metadata.
- Restrict who can publish release tags and access the self-hosted runner host.
- Keep image data and prepared inputs on the build host; do not commit generated images or credentials.

## License

GNU Affero General Public License v3.0. See [LICENSE](LICENSE).

See the [dependency lifecycle policy](docs/dependency-lifecycle-policy.md) for the rationale and the [build recipe backlog](docs/backlog.md) for planned release-capability discovery.

See [maintaining the image recipe](docs/maintaining-image-recipe.md) for the current upstream mapping and the procedure for installer changes.
