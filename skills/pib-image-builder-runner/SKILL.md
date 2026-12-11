---
name: pib-image-builder-runner
description: Provision, register, verify, or transfer a self-hosted PIB image-build runner and inspect tag-triggered build/release-manifest runs.
---

# PIB image-builder runner skill

## Before changing a runner

1. Identify the target repository, machine, runner account, current registration, runner directory, service unit, architecture and build-storage root.
2. Distinguish **adding a second runner** from **moving an existing runner**. For a second runner, use `scripts/register-runner.sh` in a new directory. Do not stop or replace the existing service. For a move, use `scripts/transfer-runner.sh` only after the operator has confirmed the exact old and new repository/name.
3. Confirm the host meets [`docs/host-setup.md`](../../docs/host-setup.md). A runner binary can register successfully on a machine that cannot build images.

## Interactive operation

- Use one visible terminal for each related registration/transfer sequence. Preserve complete output and pause on failure.
- Ask the operator only when a real token, password or confirmation prompt is present. Do not request that they paste tokens into chat.
- The registration token is entered only at the runner's interactive prompt. The removal token is read without echo and must be passed briefly through GitHub's documented `config.sh remove --token` option; warn that local processes may see it during the short removal step. Never save either token in files, logs or chat.
- Before adding a runner, verify the target directory is new and distinct from other runner directories. Before transfer, verify the displayed `.runner` identity and require the helper's exact confirmation.
- After the operation, verify both the local systemd unit and the repository's runner list/name/labels. Do not report success from a started process alone.

## Build and release verification

- Release builds are triggered by a published stable `vX.Y.Z` release. The current release selection builds `pib5edu`; manual dispatch may select any prepared variant or `all`.
- Confirm the immutable prepared run version matches the release tag. The self-hosted job must run only on a trusted tag/release or an authorized manual dispatch; never route untrusted pull requests to this host.
- Verify the build/preflight pass, the manifest's image filename/size/SHA-256 and source commits, and the uploaded release asset.
- The workflow uploads a JSON asset and never patches the release title or body. Confirm the existing release description is unchanged.
- A manifest records the image identity; it does not host or download the large image. Report this distinction plainly.

## Failure handling

On failure, read the preserved terminal/log and systemd journal before retrying. Do not start a duplicate build or create a duplicate runner registration while the prior operation is active. For a broken service, diagnose systemd first; do not remove the GitHub registration as a generic repair.
