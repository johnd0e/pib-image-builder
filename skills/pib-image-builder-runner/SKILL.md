---
name: pib-image-builder-runner
description: Provision, register, verify, or transfer a self-hosted PIB image-build runner and inspect tag-triggered build/release-manifest runs.
---

# PIB image-builder runner skill

## Before changing a runner

1. Identify the target repository, machine, runner account, current registration, runner directory, service unit, architecture and build-storage root.
2. Distinguish **adding a second runner** from **moving an existing runner**. For a second runner, use `scripts/register-runner.sh` in a new directory. Do not stop or replace the existing service. For a move, use `scripts/transfer-runner.sh` only after the operator has confirmed the exact old and new repository/name.
3. On a clean host, follow the [first deployment guide](../../docs/deploy-builder.md) from preflight through the first verified manifest. Confirm the preflight output before bootstrap and check `PIB_PORTABLE_BOOTSTRAP=PASS` before continuing. Use the visible terminal for the image password and runner token prompts. On a configured host, read the root-owned `/etc/pib-image-builder/host.json` through `scripts/host-settings.py show` and verify the configured account and storage. Use [portable host setup](../../docs/portable-builder.md) for bootstrap and migration. Supply image public keys explicitly.
4. Confirm the host meets [`docs/host-setup.md`](../../docs/host-setup.md). A runner binary can register successfully on a machine that cannot build images.

## Interactive operation

- Use one visible terminal for each related registration/transfer sequence. Preserve complete output and pause on failure.
- To obtain a registration token, open the target repository's **Settings → Actions → Runners → New self-hosted runner** page and choose the matching Linux architecture. Enter the temporary token only at the script's interactive prompt; do not paste it into chat, files, or command arguments.
- Ask the operator only when a real token, password or confirmation prompt is present. Do not request that they paste tokens into chat.
- The registration token is entered only at the runner's interactive prompt. The removal token is read without echo and must be passed briefly through GitHub's documented `config.sh remove --token` option; warn that local processes may see it during the short removal step. Never save either token in files, logs or chat.
- Before adding a runner, verify the target directory is new and distinct from other runner directories. Before transfer, verify the displayed `.runner` identity and require the helper's exact confirmation.
- After the operation, verify both the local systemd unit and the repository's runner list/name/labels. Do not report success from a started process alone.

## Build and release verification

- Release builds are triggered by pushing a stable `vX.Y.Z` tag. The release selection builds `pib4edu,pib5edu` into one manifest. Manual dispatch may select a comma-separated subset of prepared variants or `all`.
- Confirm the immutable prepared run version matches the release tag. The self-hosted job must run only on a trusted tag/release or an authorized manual dispatch; never route untrusted pull requests to this host.
- To prepare inputs manually in advance on the compatible build host, run `bash scripts/prepare-run.sh prepare --version vX.Y.Z --variant pib4edu,pib5edu` as the configured build account; use its `resume`, `fork`, and `build` commands for the corresponding immutable-run operations. To have the tag workflow reuse the prepared inputs, use the staged `pib-e2-mark-release-prepared RUN_ID` helper as shown in the [host guide](../../docs/host-setup.md#prepare-resume-fork-or-build-an-immutable-run). The workflow records release readiness after a successful build.
- Verify the build/preflight pass, the manifest's direct LAN download URL, filename/size/SHA-256 and source commits, and the uploaded release asset.
- For older candidate provenance without extracted-image SHA-256/size fields, manifest creation streams the compressed image through `zstd` and calculates those fields; verify its `RAW_IDENTITY_RECONSTRUCT_PASS` log line.
- The workflow uploads one `.rpi-imager-manifest` asset containing all selected images (JSON content) and never patches the release title or body. Confirm the existing release description is unchanged.
- A manifest records the image identity; it does not host or download the large image. Report this distinction plainly.

## Imager LAN service

- Host bootstrap enables the always-on `pib-e2-image-http.service` on TCP port `8765`. It serves Raspberry Pi Imager catalogs and verified candidate images to private-LAN clients; it does not require the GitHub release workflow to remain running.
- Every successful workflow build replaces the current LAN catalog with its selected verified candidates before manifest creation; the manifest's direct download URL points to that candidate. An operator can also publish directly with `pib-e2-ci-image-http-server publish RUN_ID pib4edu,pib5edu`. Versioned run catalogs remain available while their candidates are retained. The service has no client authentication; keep it on a trusted LAN and do not expose the port publicly.

## Failure handling

On failure, read the preserved terminal/log and systemd journal before retrying. Do not start a duplicate build or create a duplicate runner registration while the prior operation is active. For a broken service, diagnose systemd first; do not remove the GitHub registration as a generic repair.

## Shared cache

Inspect with `bash scripts/pib-cache.sh inspect`. Preview eviction with `bash scripts/pib-cache.sh prune --older-than-days 30` and add `--apply` after reviewing. Cache cleanup preserves immutable runs and published images. Automatic limits are opt-in during bootstrap.


After provisioning or changing Docker, run the documented host health check.
Require `Docker OCI import` to pass before registering or using the builder.
See [host setup](../../docs/host-setup.md) for the command and image-store
compatibility details.
