# Installed Image Builder E2 Cutover Plan

> **For agentic workers:** Use superpowers:executing-plans for the cutover tasks after operator authorization. Work from one operator-visible control session when interaction is needed.

**Goal.** Switch an installed builder to the renamed build route with a short, controlled interruption and a verified rollback point.

**Architecture.** Freeze admission, drain all uses of the old lock inode, install the new host package and staged recipe, then run one new canary. Move matching default storage paths to their neutral names while preserving data, custom mappings and public Imager addresses. Roll back by restoring the prior configuration and lock namespace while admission is closed.

**Tech stack.** Self-hosted GitHub Actions runner, Bash/Python, systemd, tmpfiles, sudoers and the root-owned recipe store.

**Design baseline.** The [active naming plan](active-e2-naming-plan.md) defines the target source. This document assumes no previous job needs to run again. A rollback restores the pre-cutover release for new work. It does not resume a run built with a different recipe.

## Configuration decision before cutover

Implement and validate the [host configuration design](active-e2-naming-plan.md#host-configuration-and-optional-multiple-instances) before changing installed paths. Decide whether multiple pipelines on one host warrant instance isolation. If the cost is substantial, retain one instance per host and document that restriction. Do not require multi-instance migration for the single-instance cutover.

If multiple instances are adopted, inventory all instances and shared host resources before maintenance. Check path, port, runner, service and privilege collisions. Drain every consumer of a shared lock or resource before changing it, and verify unaffected instances after cutover and rollback. Preserve host-wide locks for operations that cannot safely overlap.

## Operator inputs and prerequisites

- Record the authorized host and device identity, exact old and new revisions, release maintenance window, build user/group, runner registration, absolute stage/cache/data roots and filesystem/device identity from the root-owned host config. Follow [host setup](host-setup.md) for privilege boundaries and [portable builder](portable-builder.md) for settings. Capture settings and metadata without logging credential material.
- Record the current Imager base URL, port, health URL, publication index location, and a known live feed and artifact to test after the switch. Capture the old service’s enablement, drop-ins and effective ExecStart. Keep public URLs and publication records. Record the old and target state paths for the controlled move. The Imager URL `pib-e2-icon.svg` remains part of the routed feed.
- Have an independent administrator session available. Existing privileged runner commands cannot install or recover their own sudoers policy. Hold authorization to replace installed helpers, change units and runner labels, and run a disposable/non-release canary.
- Arrive with a verified release and tested host upgrade procedure. Existing `scripts/update-pib-host-helpers-install.sh` updates four sbin helpers and tmpfiles. Its outer wrapper installs the trusted selector and snapshot. The sudoers file and HTTP unit are installed by bootstrap, which includes guards against mismatched existing files and staged recipes. Use the reviewed upgrade procedure instead of assuming either existing entry point alone performs the full cutover.
- Prepare an access-controlled recovery copy of the old checkout reference, rendered staged recipe, installed helpers, selector, sudoers, tmpfiles, effective unit/drop-ins, and host config metadata. Record old lock path, owner/group/mode and device/inode. Record a reversible mapping for stage, cache, data and HTTP state. Default targets are `HOME/pib-image-stage`, `STAGE/cache/downloads`, `/var/lib/pib-image-build/data` and `HOME/.local/state/pib-image-http`. Retain custom roots unless explicitly mapped. Record the current snapshot directory and preserve it for rollback. Keep the GitHub runner registration/configuration private and document its label and service without copying credentials. Use the existing retention process for obsolete job data after the release.

## Implementation deliverable

Before using this procedure, implement and review a dedicated administrative
cutover entry point, for example `scripts/cutover-pib-image-builder-host.sh`.
Keep it separate from normal helper refresh. Require the expected host identity
and target revision, validate all rendered files before activation, and refuse
when admission or lock quiescence cannot be established. Expose a read-only
preflight and an explicit apply operation. Record each completed stage in an
access-controlled recovery directory without copying credentials. Provide a
rollback operation using that record and the matching prior checkout. Test
interrupted installation and rollback with filesystem/systemd/sudoers fixtures
before any live use. The operator performs admission and runner-label changes
through the authorized GitHub control plane and records their results.

## Task 1 — Close admission and establish a quiet boundary

- [ ] Stop new build, prepare, release, manual flash, publication and cleanup requests. Pause relevant scheduled/externally triggered work and account for queued GitHub jobs still targeting the old label. Keep the current runner able to finish any running job while draining. Confirm ordinary HTTP reads may continue until the service handover.
- [ ] Wait for GitHub jobs and detached prepare/build units to finish. Check transient units for the old prefixes `pib-e2-prepare-gh-*` and `pib-e2-build-*` including activating/deactivating states, inspect old wrapper status, and check shell jobs and tmux flash/build sessions. A finished Actions job does not prove that its detached worker has exited.
- [ ] Check for operational consumers outside CI, including cleanup and publication commands, shared-lock holders and processes waiting on the old build and staging locks. An exclusive nonblocking test using the current lock paths plus a process/open-file check provides evidence of quiescence. Acquire existing locks in their normal order. A successful lock probe alone cannot rule out a waiting process about to spawn. Keep admission closed.
- [ ] Check each proposed move with filesystem and mount information, available space, open handles and ownership. Do not move mount points or copy across filesystems implicitly. For those cases require a separate verified migration or stop. Account for the cache nested under stage without moving it twice.
- [ ] Stop the now-idle runner service and stop the old HTTP service immediately before replacing its executable/stage or unit. Preserve a stopped-state recovery copy of the publication index if its writes may be part of the transition. Verify that no old process can reopen either global lock or stage files during installation.

## Task 2 — Install and verify the host components

- [ ] With admission closed and the HTTP service stopped, move matching default roots by same-filesystem rename where safe. Preserve ownership, modes and hard links. Record each move for rollback. Update only mapped absolute paths in `host.json` and publication records atomically, retaining URLs and unrelated fields. Verify the resolved paths and underlying device identities before rendering. Keep the prior configuration and index in the recovery set.
- [ ] Render from the new trusted checkout using the updated `/etc/pib-image-builder/host.json`. Check the configured user/group, target storage and device identities, HTTP state and unchanged port, and `/run/lock/pib-image-build.lock`. Prepare new installation paths out of place before activation.
- [ ] Validate the new sudoers fragment with `visudo -c -f` and the rendered HTTP unit with `systemd-analyze verify`. Check root ownership and expected modes before activation. Install the root-owned control `/usr/local/sbin/pib-build-control`, validator, `/usr/local/sbin/pib-check-builder`, cleanup helper and selector before granting sudo access. Install the new sudoers fragment at `/etc/sudoers.d/pib-build-control` using an atomic same-directory replacement and validate effective sudo policy. Confirm the build account has only the intended command grants. Remove the superseded fragment before reopening admission.
- [ ] Install the new tmpfiles rule and instantiate `/run/lock/pib-image-build.lock` with `systemd-tmpfiles --create /etc/tmpfiles.d/pib-image-build-lock.conf`. Confirm a regular file, no symlink, `root:<build-group>` and mode `0660`. Record its device/inode. The old lock can remain as an inert filesystem entry for rollback while all old launch paths and the old tmpfiles rule are disabled. New activity must exclusively use the new path. During same-version refresh, require the recorded new inode to survive. A reboot can recreate the transient file after all users have gone away.
- [ ] Install a fresh root-owned snapshot and stage the same rendered recipe under the configured stage root. Use the approved update procedure and the appropriate stage/build lock protocol for the target revision. Keep both package operations within the maintenance window. Verify the snapshot selects `pib-build-worker` and check its owner, modes and hashes and compare the staged digest to the install evidence. Keep the pre-cutover snapshot and stage backup available for operational rollback.
- [ ] Disable the old HTTP unit before enabling the new `pib-image-http.service`. Review drop-ins for references to renamed executable or variables, transfer the settings still needed, reload systemd, and start only the new service on the existing port. Check its effective ExecStart, account and arguments.
- [ ] Change the runner custom label to `pib-image-builder`, confirm the runner group and architecture are unchanged, and verify the build, inspection and publication workflows all target that label. Remove the old label as part of this transition. Keep regular admission closed while allowing the designated canary. Confirm no old queued job can claim the new runner.

## Task 3 — Validate and reopen

- [ ] As the configured build account, run `sudo -n /usr/local/sbin/pib-build-control check` and `bash scripts/check-build-host.sh` from the exact deployed checkout. Verify sudo policy lookup, new tmpfiles and lock identity, installed helper comparison and matching trusted recipe. Review `systemctl status pib-image-http.service --no-pager --full` and the journal if a check fails.
- [ ] Verify the configured paths are writable by the intended accounts and backed by the expected mounted filesystems. Check that missing mounts are rejected in fixtures. If multi-instance support was adopted, verify each instance's health, publication and cleanup independently and check shared-resource serialization.
- [ ] Verify `/healthz` locally and through the configured LAN origin. Fetch the recorded live feed and icon, and check the recorded artifact using the ordinary authorized publication read path. Compare published URLs and byte size with the pre-cutover checks. Confirm the new service reads the migrated index and uses the new global mutex for publication writes.
- [ ] Re-enable runner connectivity for the one canary using the new revision. Prepare new inputs, verify selected trusted snapshot, build one reviewed variant, observe the new transient service and status, and verify manifest, candidate and checksums. Use a disposable/authorized target. Avoid public release tagging or publication unless specifically authorized. Keep broad admission closed until the canary is terminal and all checks pass.
- [ ] Reopen regular requests. Record the exact revision, runner label, lock device/inode, health and feed checks, new run ID, terminal state and any remaining hardware acceptance work. Keep the rollback set until the authorized release owner closes the window. Historic markers and files follow existing retention.

## Rollback

A host-helper mismatch, failed sudo validation, wrong lock or storage mapping, failed Imager checks, inability to schedule on the new label or failed canary blocks reopening traffic. Preserve diagnostic output.

1. Keep admission closed. Stop the new runner and wait for or explicitly cancel the canary with `pib-build-control`. Verify detached new units, stage users and global lock users have exited. Stop and disable the new HTTP service before restoring the old one.
2. Use the independent administrator session to restore the previous root helpers, selector, sudoers, tmpfiles and staged recipe and select the previous checkout revision. Validate sudoers before activation and systemd definitions before reloading. Restore old effective drop-ins and the prior runner label together with the prior workflow revision. Restore the recorded account and storage config. Reverse recorded storage moves while services remain stopped, checking for conflicting new data before each move. Reverse mapped publication paths without losing valid records. Restore the saved index only if a proven corrupt or incompatible migration changed it, after checking for valid records.
3. Re-establish the old tmpfiles lock configuration and verify the old lock inode if it was kept. If absent, recreate it only after confirming complete quiescence, then check owner/group/mode. Disable the new path’s tmpfiles rule and privileges before reopening. Never combine a functioning old runner with new lock consumers.
4. Start the prior HTTP unit and verify the same origin, live feed, icon and artifact. Verify old host preflight and trusted snapshot, and that the prior workflow routes to the recovered runner. Quarantine any incomplete new test run for diagnosis. A fresh canary on the restored release can validate new work. Reopen admission after the restored checks pass.
