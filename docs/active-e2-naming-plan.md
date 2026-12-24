# Active E2 Naming Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task by task after review. The host transition is a separate authorized operation.

**Goal.** Adopt neutral names throughout the active locked image builder and produce one recipe for new preparations.

**Architecture.** Update producers, consumers and packaged files together. Keep the existing immutable-run format and cut over installed host components as a single release. Use the same rendered recipe for staging and trusted installation.

**Tech stack.** Bash, Python 3, GitHub Actions, systemd, tmpfiles, sudoers, PiMod and KVM.

**Design baseline.** Local `b09b068` retired the unlocked route. The previous [filename migration](recipe-naming-migration-plan.md) supported two frozen generations. The current scope covers only future preparations. The [host transition plan](e2-host-cutover-plan.md) covers deployment and rollback.

## Constraints and contracts

- Support exactly one current frozen naming set. Remove branches for historical file sets, historical worker names and legacy staged layout. Keep the existing lock schema version and `urn:pib-image-builder:build-lock:v1` identifier because the JSON format stays the same. Historical artifacts can age out under the existing retention policy.
- Keep host-specific `stage_root`, `cache_root`, `data_root`, account, mount/device identity, stage lock basename and configuration schema. Keep current defaults, including the E2 strings in the default storage paths. They are location parameters. This change does not require relocating storage.
- Rename the global mutex to `/run/lock/pib-image-build.lock` with `/etc/tmpfiles.d/pib-image-build-lock.conf`. Retain the same inode while processes are using a given lock and across same-version helper refresh. Switch to the new inode only after draining all old lock users. Preserve root ownership, configured build group, mode `0660`, lock order, lock modes and deadlines.
- Keep the configured Imager origin, TCP port, bind/access policy, request paths, existing icon URL `pib-e2-icon.svg`, artifact names and publication state location. Preserve the records and behavior of live feeds, including publication and cleanup synchronization. The service and server executable can have neutral names independently of those addresses.
- Preserve workflow file path, dispatch inputs, job outputs, public release naming, build status file schema and like-for-like release semantics. No alias is needed for removed historical helper, marker, environment or unit names. Coordinate changes to actively used documented interfaces with their consumers before cutover.

## Name map and ownership

| Current name or family | Target | Consumers to update together |
| --- | --- | --- |
| `scripts/bootstrap-pib-e2-host.sh`, `scripts/update-pib-e2-host-helpers.sh` | `scripts/bootstrap-pib-image-builder.sh`, `scripts/update-pib-image-builder-helpers.sh` | Workflow syntax list, host guides, `scripts/Invoke-PibBuilderHostSetup.ps1`, inner helper usage and filenames passed to render-tree. Keep the distinct inner `*-install.sh` files. |
| Active `recipe/pib-e2-*` files | Drop `e2-` after `pib-`, except the special cases below | `prepare-run.sh`, `build-image.sh`, `ci-prepare.sh`, release recovery, acquire helpers, KVM, frozen file lists, Pifile, host render allowlist and tests. Include active flash interlock and worker, acquisition helpers, release marker helpers and schema filename. Keep `pib-build-locked-variants` and `pib-locked.Pifile` as written. |
| `pib-e2-ci-image-http-server`, `pib-e2-image-http.service` | `pib-image-http-server`, `pib-image-http.service` | Unit ExecStart, bootstrap/upgrade, restart, workflow publication, export script import, readiness and rendered account tests. Preserve published icon URL and existing index path. |
| Installed `/usr/local/sbin/pib-e2-*`, sudoers file and selector | `/usr/local/sbin/pib-*`, `/etc/sudoers.d/pib-ci-runner`, `/usr/local/libexec/pib-trusted-recipe` | Bootstrap and update helpers, checkout preflight, workflow, runtime wrapper, system administration, KVM and docs. Keep snapshot root `/usr/local/lib/pib-image-builder/recipes`. |
| Global lock and tmpfiles rule | `/run/lock/pib-image-build.lock`, `pib-image-build-lock.conf` | Bootstrap, host updater, prepare/build/fork, cleanup and recovery, publication, KVM, preflight and test fixtures. Inventory literal paths and constants as well as direct flock calls. |
| Runner label `pib-e2-image-builder`, workflow groups and transient prefixes | `pib-image-builder`, `pib-image-builder-…`, `pib-prepare-gh-…` and `pib-build-…` | Registration/transfer, workflow, prepare control, wrapper start/status/tail/cancel, inspection and host tooling. The existing per-run status filenames and behavior stay the same. |
| `PIB_E2_*`, actively parsed `E2_*`, sourced `pib_e2_*` symbols | `PIB_IMAGE_*`, `PIB_IMAGE_*`, `pib_image_*` | Align shell producers, Python readers and workflow parsers. Keep unrelated `PIB_*` names. Document the new CLI environment for KVM and manifest export. |
| Image-installed `pib-e2-*`, `99-pib-e2-update-ip` and image-local directories | `pib-*`, `99-pib-update-ip`, `/opt/pib-image`, `/etc/pib-image`, `/usr/local/lib/pib-image`, `/var/lib/pib-image`, `/var/log/pib-firstboot.log` | New image only. Update Pifile destinations, systemd dependencies, dispatcher, marker paths, locked preflight and SD/first-boot inspection together. Check collisions with packages/installer and use `pib-image-*` where a neutral path would collide. |

The locked flash interlock and its worker must still agree on `pib-flash-…` tmux names and `/run/pib-flash-….confirmed` markers. Preserve existing confirmation semantics. The published icon URL may be backed by an internally renamed asset. The first-boot service can use `pib-first-boot.service`, distinct from the separate installer’s `pib-first-install.service`.

## Task 1 — Inventory and freeze the target set

- [ ] Verify the baseline commit and inventory tracked references with `git grep -n -Ei 'pib[-_]e2|PIB_E2_|E2_|e2-stage|/pib-image-build/e2|pib-build-e2'`. Split active callers from historical docs and deliberate retained interfaces above. Verify candidate destinations against filesystem, unit and command name collisions.
- [ ] Map every recipe file in `recipe/pib-finalize-inputs` and each required file in `recipe/pib-e2-validate-build-lock` to an active consumer. Preserve SHA-256, path, size, ownership and executable checks. Remove validator logic that makes files optional solely for historical preparations. Keep any genuine current mode-specific behavior.
- [ ] Update `scripts/install-trusted-recipe.py` and the renamed privileged wrapper to recognize exactly `pib-build-locked-variants`. Have the validator reject mixed names and wrong hashes before worker launch. Adjust `tests/test-recipe-naming-compatibility.py` for current acceptance, historical-name rejection, missing/extra/tampered file cases, and trusted worker rejection. Rename the test if its name no longer describes the checks.

## Task 2 — Update shared runtime and tooling

- [ ] Rename the active host and staged helper sources as mapped. Update every literal basename branch and literal substitution in `scripts/host-settings.py`; verify default and custom user/group, stage, cache and data paths. Do not combine this with a renderer redesign.
- [ ] Update all global mutex callers and tmpfiles rule in one patch. Verify the staging lock is acquired in the existing order relative to the build lock. Cover build, cleanup, publication, preflight and refresh. Keep the separate per-run locks and candidate/download cache locks.
- [ ] Update machine contracts end to end. In particular change both sides of `E2_INPUT_PREPARATION_PASS`, `E2_RECIPE_STAGE_SHA256`, `E2_CI_BUILD_STARTED` and `E2_CI_BUILD_ALREADY_ACTIVE`. Update `PIB_E2_TRUSTED_RECIPE_DIR` and both deadline variables on both sides of the launch boundary. Keep exit codes, retry markers and required tags consistent.
- [ ] Update all readers of `PIB_E2_{RUNS,LOGS,CANDIDATE}_ROOT`, `PIB_E2_IMAGER_BASE_URL` and the HTTP unit environment. Update KVM and docs. Confirm command, variable and label use in actual deployments. Coordinate known callers. A search of connected source cannot establish the absence of private automation.
- [ ] Provide the host install/upgrade entry point required by the [transition plan](e2-host-cutover-plan.md). The existing refresh does not install sudoers or the HTTP unit. Have the install path render and validate both, prepare the selector and snapshot, and provide verifiable failure status. Keep clean bootstrap and ordinary same-version refresh working independently.

## Task 3 — Update the new image and verify its consumers

- [ ] Rename image-installed helpers, units, image-owned directories and logs together with `recipe/pib-locked.Pifile`, locked renderer and preflight, KVM, SD inspection and first-boot fixtures. Keep ordering, conditions, permission bits and first-boot behavior. Recheck `After=`, `Wants=`, `WantedBy=` and `ExecStart=` wherever a unit name or path changes.
- [ ] Coordinate the current first-boot diagnostics in the PIB 2 checkout. `setup/helpers/pib-boot-evidence.sh` consumes the old unit and log names. `setup/helpers/inspect-sd-firstboot.ps1` pins the inspector commit and hash. Advance the pin and SHA together after the new source is published through the normal workflow. An old commit remains fetchable, but its inspector is not evidence that it can inspect a new image. Align the helper README and fixtures with the new names.

## Task 4 — Validation and acceptance

- [ ] Verify LF bytes and final LF for modified Bash files, then use `bash -n` on them, compile changed Python and run `git diff --check`. Inspect rename and literal scans. Identify deliberate compatibility-sensitive addresses that remain from the constraint list.
- [ ] Run targeted checks for current lock rejection, portable rendering, lock budget, CI privilege/startup, workflow dispatch, HTTP readiness/publication, release manifest and first-boot. Use `python3 tests/test-recipe-naming-compatibility.py` (or its new filename), `python3 tests/test-portable-builder.py`, `bash tests/test-lock-budget.sh`, `bash tests/test-ci-privilege-wrapper.sh`, `bash tests/test-prepare-worker-startup.sh`, `bash tests/test-workflow-dispatch.sh`, `bash tests/test-image-http-publication.sh` and `bash tests/test-release-manifest.sh`. Run KVM tests if KVM is shipped in this revision.
- [ ] Run the [canonical portable-builder suite](portable-builder-validation.md), including GHCR with the renamed argument `recipe/pib-fetch-ghcr-image.py`, Docker load and ARM64 account container fixture in suitable disposable environments. Record exact commands and revision. A missing platform or fixture is an open check.
- [ ] Exercise new preparation, trusted snapshot selection, build, status, cancellation/retry, and unpublished candidate handling on a disposable authorized host. Verify new image first boot separately on authorized hardware. Prove an existing live-style Imager index, icon link, artifact URL and `/healthz` keep working with the renamed service. Record results for host cutover review.
