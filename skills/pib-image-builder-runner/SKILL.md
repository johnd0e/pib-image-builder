---
name: pib-image-builder-runner
description: Provision, register, verify, or transfer a self-hosted PIB image-build runner.
---

# PIB image-builder runner skill

1. Identify the target repository and host, current runner identity, account,
   installation directory, service and storage. Confirm whether the operator
   is adding a second runner or moving an existing installation. Require the
   exact old and new repository and runner name for a transfer.
2. On a clean host, follow [portable provisioning](../../docs/portable-builder.md#host-setup).
   Check `HOST_PREFLIGHT=PASS` and `PIB_PORTABLE_BOOTSTRAP=PASS`. On an
   installed host, review `python3 scripts/host-settings.py show` and confirm
   the account and storage. Require the
   [host checks](../../docs/host-setup.md#verify-the-build-host), including the
   Docker OCI probe, before scheduling builds. Resolve paths from the host
   settings. Fresh installs default to `HOME/pib-image-stage`,
   `STAGE/cache/downloads`, `/var/lib/pib-image-build/data` and
   `HOME/.local/state/pib-image-http` after the naming change. Existing hosts
   retain their effective paths, including old defaults. Follow the
   [cutover plan](../../docs/portable-builder.md#existing-hosts-and-rollback) and preserve data and
   publication records.
3. Follow [runner operations](../../docs/runner-operations.md) for registration
   or transfer. Use a distinct installation directory for an additional
   runner. Preserve other registrations and check the displayed identity
   before accepting the transfer confirmation. Keep untrusted pull request
   jobs off the build host.
4. Use one visible terminal for the sequence and preserve its output. Ask the
   operator for input only when an actual confirmation, password or token
   prompt needs it. Enter secrets only at the helper's prompts. See the
   [transfer procedure](../../docs/runner-operations.md#transfer-an-existing-runner)
   for the removal token's brief exposure to local process listings.
5. Verify the intended local systemd unit is active and the GitHub runner
   list shows the expected repository, name, labels and online state.
   Diagnose a service failure through its status and journal before
   re-registering. For a requested first build or publication, follow the
   [deployment walkthrough](../../docs/deploy-builder.md) and
   [workflow skill](../pib-image-builder-workflow/SKILL.md) through verification.
