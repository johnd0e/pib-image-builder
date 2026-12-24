# Installed Image Builder E2 Cutover Plan

Switch the authorized host to the renamed builder during a maintenance window. Run one installed pipeline per OS. Work already queued or started belongs to its original deployment. After cutover or rollback, start fresh jobs with the active recipe and workflow revision.

## Prepare

- Verify the HTTP state device with `findmnt -nro SOURCE --target PATH`, using
  the existing publication directory. Export the candidate settings with
  `python3 scripts/host-settings.py export-upgraded-config --http-device /dev/DEVICE`.
  The export refuses a device mismatch and does not change the installed file.
  Record the host identity, old and target commits, runner service and label, and the effective host configuration at `/etc/pib-image-builder/host.json`. Record the expected mounts and filesystem identities for stage, cache, data and HTTP state. Record the current lock path, device/inode and permissions, the service configuration, enablement state and drop-ins, and a live feed, icon and artifact to check.
- Keep an administrator session and a protected recovery copy of the old installed files, configuration, staged recipe, trusted selector and snapshot. Record the effective storage paths and completed steps. Use the reviewed install procedure for the changed helpers, sudoers and HTTP unit. The ordinary helper refresh installs helpers and sudoers. Install the HTTP unit separately. Test the procedure and its reversal on fixtures before using it on the host.
- Record the default-branch workflow revision and the controls for disabling and restoring the build, inspection and publication workflows. Coordinate the publication and dispatch freeze with operators and external automation, including release-tag pushes. Record the switch and rollback order for the workflow routing and runner label.

## Freeze and drain

1. Close admission to workflows, including manual dispatch and tag-triggered builds. Disable the affected workflows and pause their external triggers. Block manual prepares, builds, publication, flash and cleanup during maintenance. Inspect existing Actions runs, including jobs awaiting approval and cloud release publication. Cancel pending runs and drain running work or cancel it through its normal controls and verify termination.
2. Check for detached preparation and build units under `pib-e2-prepare-gh-*` and `pib-e2-build-*`, including units still starting or stopping. Check wrapper status, shell and tmux sessions, and publication and cleanup processes. Confirm there are no holders or waiters on the current stage and global locks. Use nonblocking exclusive probes in the normal lock order alongside process and open-file checks.
3. Stop the idle runner, then stop the HTTP service before touching its code or state. Take a recovery copy of the stopped publication index. Keep admission closed and stop the transition if quiescence cannot be verified.

## Switch the host and verify

1. Verify the expected filesystem identities, intended account access and space. Preserve the effective stage, cache, data and HTTP state paths from the installed configuration, including old defaults. Record them explicitly before applying the new configuration defaults. Refuse an unexpected mount or an ambiguous path; leave storage in place.
2. Validate the updated host config with the preserved paths. Leave status, publication records, checksum sidecars and immutable run inputs unchanged. Verify the retained artifact paths and run sha256sum --check on their sidecars. Release recovery must reject a marker that selects a run from the retired naming set.
3. Install the reviewed upgraded host.json with the preserved paths. Render the tmpfiles rule from the root-controlled target revision using the installed configuration. Install the rule, create the new lock and verify its ownership, mode and inode. Run the ordinary helper refresh and verify the trusted snapshot, selector, helpers and sudoers. Stage the matching recipe. Disable old launch paths and the old tmpfiles rule after the drain. Keep the old lock inert for rollback. Start only fresh jobs after verification.
4. Validate the sudoers fragment with `visudo -c -f` and the unit with `systemd-analyze verify`. Grant sudo access only after the trusted snapshot, selector and helpers are installed and verified. Confirm the effective build-account grants and retire the old fragment. Record `systemctl is-enabled pib-e2-image-http.service` before disabling the old unit. Install the rendered HTTP unit, carry forward reviewed drop-ins and run `sudo bash scripts/restart-image-http.sh` after staging the matching server code. This reloads systemd, checks the port, restarts the service and verifies readiness on the existing port. If the old unit was enabled, run `systemctl enable pib-image-http.service` and verify `systemctl is-enabled` for the replacement. If it was disabled, record that state and resolve the intended builder service enablement before reopening admission. Use an explicit `Environment=PIB_IMAGE_HTTP_PORT=...` drop-in for a custom port; remove the port's dependency on EnvironmentFile. The HTTP port check rejects EnvironmentFile for this unit. Ordinary helper refresh leaves the HTTP unit unchanged.
5. Put the matching workflow revision on the default branch and confirm all three workflows route to `pib-image-builder`. Change the runner label, dropping the old label. Confirm admission is still closed and the old queue is empty.
6. Run `sudo -n /usr/local/sbin/pib-build-control check` as the build account and `bash scripts/check-build-host.sh` from the deployed checkout. Verify local and LAN `/healthz`, the retained feed and `pib-e2-icon.svg` URL, and the known artifact. Check that the retained publication index resolves to valid files.
7. Prepare and build one variant locally with fresh inputs. Check the trusted recipe, worker status, candidate, manifest and checksums. The current Actions build publishes to LAN Imager even with release upload disabled. If LAN publication is explicitly authorized and normal admission can stay frozen, start the runner after host checks pass and use a fresh Actions dispatch from the active default branch for the canary. Otherwise start the runner once the local canary passes. Reopen regular workflows and triggers after verification and record the revisions, runner label, lock identity, feed checks and canary result. Use fresh dispatches for new requests.

## Roll back

1. Keep admission closed. Disable the affected workflows and triggers, cancel pending work and drain or cancel running work, including cloud publication and detached units under `pib-prepare-gh-*` and `pib-build-*`. Repeat the process and lock checks before stopping the runner and new HTTP service.
2. With writers stopped, restore the old config, helpers, staged recipe, trusted selector, sudoers, tmpfiles and HTTP service configuration. Storage stays at its original paths. Preserve valid records written during maintenance. Keep incomplete new runs for diagnosis under existing retention and reject their markers if the old release cannot use them.
3. Remove the new launch paths and sudo grants from service, restore the previous lock configuration, and verify lock identity and permissions. Restore the previous default-branch workflow routing with a normal revert or a reviewed forward change, and restore the old runner label. Start the restored runner and verify it is online with the old label. Verify the workflow and runner agree before re-enabling admission.
4. Verify the restored host preflight, trusted snapshot, Imager health, feed, icon and artifact. Use fresh inputs for a rollback canary and apply the same publication controls. Reopen after the restored checks pass. Never rerun Actions runs from before the transition.

## Observed cutover, 2026-12-24

The new HTTP service returned catalog format 2, and the retained catalog,
icon and artifact responded. Host preflight and trusted recipe checks passed.
The local pib5edu v0.7.24 canary
`20261224T194821Z-v0.7.24-412643` passed image preflight and verification
with exit 0. Evidence is in `/home/pib/pib-cutover-canary.log` on the worker.
The runner returned online with label `pib-image-builder` and all three
workflows were enabled. The canary was not published. Rollback and physical
first boot were not exercised.
