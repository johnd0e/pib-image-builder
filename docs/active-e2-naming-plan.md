# Active E2 Naming Implementation Plan

Source changes merged in PR 33. The worker cutover and normal canary passed; see the [cutover record](e2-host-cutover-plan.md) and [experiment status](experiment-status.md) for remaining boundaries.

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task by task after review. The host transition is a separate authorized operation.

**Goal.** Adopt neutral names throughout the active locked image builder and produce one recipe for new preparations.

**Architecture.** Update producers, consumers and packaged files together. Keep the existing immutable-run format and cut over installed host components as a single release. Use the same rendered recipe for staging and trusted installation.

**Tech stack.** Bash, Python 3, GitHub Actions, systemd, tmpfiles, sudoers, PiMod and KVM.

**Design baseline.** The [Simplify redundant builder names](backlog.md#simplify-redundant-builder-names) backlog item covers the whole active naming surface. Local `b09b068` retired the unlocked route. The previous [filename migration](recipe-naming-migration-plan.md) supported two frozen generations. The scope covers new preparations. Keep retained artifacts under existing retention, and reject release recovery if an old or mixed marker selects an incompatible run. The [host transition plan](e2-host-cutover-plan.md) covers deployment and rollback.

## Constraints and contracts

- Support exactly one current frozen naming set. Remove branches for historical file sets, historical worker names and legacy staged layout. Keep the existing lock schema version and `urn:pib-image-builder:build-lock:v1` identifier because the JSON format stays the same. Historical artifacts can age out under the existing retention policy.
- Keep the configured account, mount/device identities, stage lock basename and existing configuration fields. Extend the schema only for required configurable paths. Adopt neutral default storage paths: `HOME/pib-image-stage`, `STAGE/cache/downloads`, and `/var/lib/pib-image-build/data`. Use `HOME/.local/state/pib-image-http` for HTTP publication state. Use these defaults only for fresh installations. For an installed host, preserve all effective stage, cache, data and HTTP state paths, including old defaults, as explicit settings. Preserve data and publication records.
- Rename the global mutex to `/run/lock/pib-image-build.lock` with `/etc/tmpfiles.d/pib-image-build-lock.conf`. The decision is to rename the lock with the other active components. No old jobs or compatibility layer are retained. During the one-time cutover, stop admission and verify no old processes hold or await the lock before switching paths. Keep the new inode stable across subsequent refreshes. Disable the old tmpfiles rule and launch paths after the switch. Preserve root ownership, configured build group, mode `0660`, lock order, lock modes and deadlines.
- Keep the configured Imager origin, TCP port, bind/access policy, request paths, existing icon URL `pib-e2-icon.svg`, artifact names. Keep the installed publication state at its current path and preserve its records and public URLs. Preserve the records and behavior of live feeds, including publication and cleanup synchronization. The service and server executable can have neutral names independently of those addresses.
- Preserve workflow file path, dispatch inputs, job outputs, public release naming, build status file schema and like-for-like release semantics. No alias is needed for removed historical helper, marker, environment or unit names. Coordinate changes to actively used documented interfaces with their consumers before cutover.

## Host configuration and instance decision

- Make the root-owned host configuration the source of deployment paths for
  bootstrap, workers, privileged helpers, cleanup, HTTP and KVM. Keep fixed OS
  installation locations and paths inside the produced image as separate
  contracts. Replace deployment-path text substitutions with explicit values
  or a generated, validated configuration consumed by the relevant scripts.
  Migrate existing `host.json` fields in place during cutover and keep the prior
  file for rollback. Privileged helpers must read the validated root-owned
  configuration directly.
- Preflight must verify the intended filesystem is mounted and writable by
  the required account before creating data. Record expected filesystem
  identity in the configuration from operator-supplied provisioning inputs before
  checking the host. Refuse an absent or mismatched mount even if the parent
  filesystem is writable. Check permissions, ownership, path overlap
  and available space. Keep the publication state path configurable.
- Keep one installed pipeline per OS. The temporary test use case does not
  justify separate host configurations, privileged policies, service ports,
  job namespaces and lock coordination. A second checkout alone cannot
  safely bootstrap over the same system installation. Use isolated local
  fixtures for rendering tests and a controlled serial canary for the
  installed pipeline. Use a disposable ARM64 environment for independent
  full-install acceptance; verify its readiness before relying on it.
- Keep shared download-cache locking and validation intact.

## Naming decisions

| Group | Decision and reason |
| --- | --- |
| Generation and route markers | Remove `e2` and the adjective `locked` from active source and worker names. After the unlocked route was removed, these words do not help an operator choose an entry point. Keep the noun `lock` where it denotes a checked build-lock manifest, real synchronization lock, lock budget or flash interlock. Preserve the format and the checks. |
| Hardware variants and release modes | Keep `variant` in selector, read/write helpers, hardware inputs, output names and per-variant status. These identify actual distinct robot configurations. Drop `variants` from generic run/worker names. Keep `prepare`, `build`, `fork`, `ready`, `prepared` and the distinction between candidate and publication. They identify different operations or run states. |
| CI, jobs and privilege | Name commands after their roles. The old CI build client is called by both manual and CI launchers. The privileged helper controls build lifecycle and authorization. The detached preparation worker and the job launcher serve different levels of the call chain. Keep `runner` for actual GitHub runner registration/transfer. Keep the workflow id and job distinctions; tests that exercise CI integration may retain `ci` in their names. |
| Workflows and public interfaces | Keep names and files for `pib-image-builder.yml`, `inspect-build-host.yml` and `publish-existing-images.yml`. The latter two serve inspection and publication without building. The dispatch helper targets the primary workflow by path. Update the self-hosted label in all three workflows and both registration scripts. Keep dispatch inputs, outputs, public artifact names and Imager API paths, including the already issued icon URL. |
| Configuration and platform roles | Keep `docker-compose.offline.yaml`: first boot uses it as the offline override, separate from the application Compose config. Keep `host.json` and its schema. Use the new defaults for fresh hosts and preserve all installed storage bindings. Keep the build-lock schema name stem, `build-lock.json`, snapshot directory and trust format. Remove generation markers from sudoers/tmpfiles basenames and owned image paths. Keep `KVM`, `GHCR`, `Ollama`, `first-boot`, `wifi-radio`, `audio-defaults`, `voice-hermes-view`, and `.service` when they identify real platforms, services, resources or file types. Preserve the dispatcher order in `99-pib-update-ip`. |
| Log and environment contracts | Drop redundant `CI_` from lifecycle markers emitted by the shared build client/control path and `LOCKED_` from the renderer success marker. Use the neutral environment namespace and update its live producers and consumers together. Keep the independent status file formats and values. |

## Name map and ownership

| Current name or family | Target | Consumers to update together |
| --- | --- | --- |
| `scripts/bootstrap-pib-e2-host.sh`, `scripts/update-pib-e2-host-helpers.sh` | `scripts/bootstrap-pib-image-builder.sh`, `scripts/update-pib-image-builder-helpers.sh` | Workflow syntax list, host guides, `scripts/Invoke-PibBuilderHostSetup.ps1`, bootstrap installer and the consolidated refresh entry point. Keep the distinct bootstrap installer. |
| Active `recipe/pib-e2-*` files | Drop `e2-` after `pib-`, except the special cases below | `prepare-run.sh`, `build-image.sh`, `ci-prepare.sh`, release recovery, acquire helpers, KVM, frozen file lists, Pifile, host render allowlist and tests. Include acquisition helpers, release marker helpers and `pib-build-lock.schema.json`. Leave `pib-select-variants`, `pib-set-image-variant` and target `pib-read-variant` specific to hardware selection. |
| `pib-build-locked-variants`, `pib-e2-run-locked-variants` | `pib-build-worker`, `pib-run-build` | Root trusted worker and unprivileged lock-file entry point respectively. Update finalizer, validator, selector, wrapper, preparation dispatcher, renderer allowlists, inspection regex, KVM and fixtures. Keep existing arguments and selection behavior. |
| `pib-render-locked-pifile`, `pib-locked.Pifile` | `pib-render-pifile`, `pib-image.Pifile` | Build worker, finalizer, validator, renderer fixtures and source completeness checks. Keep template/lock arguments and substitutions. Emit `PIB_IMAGE_PIFILE_RENDER_PASS`. |
| `pib-e2-flash-locked-interlock`, `pib-e2-flash-locked-worker` | `pib-flash-interlock`, `pib-flash-worker` | Keep the distinction between preflight/confirmation and the process that writes the SD card. Update staging and published flashing instructions together. |
| `pib-e2-ci-build`, `pib-e2-ci-prepare-worker`, `scripts/ci-prepare.sh` | `pib-build-client`, `pib-prepare-worker`, `scripts/prepare-build-job.sh` | `build-image.sh`, `pib-run-build`, privileged wrapper, workflow, host renderer and lifecycle fixtures. Keep manual and Actions entry paths. |
| `pib-e2-ci-runner-privileged`, `pib-e2-ci-runner.sudoers`, `pib-e2-bootstrap-runner`, `pib-e2-check-runner` | `pib-build-control`, `pib-build-control.sudoers`, `pib-bootstrap-builder`, `pib-check-builder` | Install the control and check commands at the new sbin names and the policy at `/etc/sudoers.d/pib-build-control`. Update policy command path and every consumer. |
| `pib-e2-ci-image-http-server`, `pib-e2-image-http.service` | `pib-image-http-server`, `pib-image-http.service` | Unit ExecStart, bootstrap/upgrade, restart, workflow publication, export script import, readiness and rendered account tests. Preserve the published icon URL and migrate the default publication index path. |
| Installed `/usr/local/sbin/pib-e2-*`, sudoers file and selector | `/usr/local/sbin/pib-*` except explicit names above, `/etc/sudoers.d/pib-build-control`, `/usr/local/libexec/pib-trusted-recipe` | Bootstrap and update helpers, checkout preflight, workflow, runtime wrapper, system administration, KVM and docs. Keep snapshot root `/usr/local/lib/pib-image-builder/recipes`. |
| Global lock and tmpfiles rule | `/run/lock/pib-image-build.lock`, `pib-image-build-lock.conf` | Bootstrap, host updater, prepare/build/fork, cleanup and recovery, publication, KVM, preflight and test fixtures. Inventory literal paths and constants as well as direct flock calls. |
| Runner label `pib-e2-image-builder`, workflow groups and transient prefixes | `pib-image-builder`, `pib-image-builder-…`, `pib-prepare-gh-…` and `pib-build-…` | Registration/transfer, workflow, prepare control, wrapper start/status/tail/cancel, inspection and host tooling. The existing per-run status filenames and behavior stay the same. |
| `PIB_E2_*`, actively parsed `E2_*`, sourced `pib_e2_*` symbols | `PIB_IMAGE_*`, `PIB_IMAGE_*` (drop the old `CI_` where it described the shared path), `pib_image_*` | Align shell producers, Python readers and workflow parsers. Keep unrelated `PIB_*` names. Document the new CLI environment for KVM and manifest export. |
| Image-installed `pib-e2-*`, `99-pib-e2-update-ip` and image-local directories | `pib-*`, `99-pib-update-ip`, `/opt/pib-image`, `/etc/pib-image`, `/usr/local/lib/pib-image`, `/var/lib/pib-image`, `/var/log/pib-firstboot.log` | New image only. Update Pifile destinations, systemd dependencies, dispatcher, marker paths, locked preflight and SD/first-boot inspection together. Check collisions with packages/installer and use `pib-image-*` where a neutral path would collide. |

The locked flash interlock and its worker must still agree on `pib-flash-…` tmux names and `/run/pib-flash-….confirmed` markers. Preserve existing confirmation semantics. The published icon URL may be backed by an internally renamed asset. The first-boot service can use `pib-first-boot.service`, distinct from the separate installer’s `pib-first-install.service`.

## Task 1 — Inventory and freeze the target set

- [ ] Verify the baseline commit and inventory tracked references with `git grep -n -Ei 'pib[-_]e2|PIB_E2_|E2_|e2-stage|/pib-image-build/e2|pib-build-e2'`. Split active callers from historical docs and deliberate retained interfaces above. Verify candidate destinations against filesystem, unit and command name collisions.
- [ ] Map every recipe file in `recipe/pib-finalize-inputs` and each required file in `recipe/pib-e2-validate-build-lock` to an active consumer. Preserve SHA-256, path, size, ownership and executable checks. Remove validator logic that makes files optional solely for historical preparations. Keep any genuine current mode-specific behavior. Test that release recovery rejects retired or mixed recipe names selected through either a prepared or ready marker.
- [ ] Update `scripts/install-trusted-recipe.py` and the renamed privileged wrapper to recognize exactly `pib-build-worker`. Have the validator reject mixed names and wrong hashes before worker launch. Adjust `tests/test-recipe-naming-compatibility.py` for current acceptance, historical-name rejection, missing/extra/tampered file cases, and trusted worker rejection. Rename it to `tests/test-current-recipe-names.py` and update its invocations.

## Task 2 — Update shared runtime and tooling

- [ ] Implement the host configuration decision above. Verify all deployment-path consumers, including privileged helpers, HTTP state, cleanup and KVM, against the same validated configuration.
- [ ] Rename the active host and staged helper sources as mapped. Update every literal basename branch and literal substitution in `scripts/host-settings.py`; use the neutral defaults above, derive the default cache from the stage root, and verify default and custom user/group, stage, cache, data and HTTP state paths. Update bootstrap, cleanup, inspection, export, service and KVM consumers together. Limit renderer changes to the deployment-path contract; avoid an unrelated redesign.
- [ ] Preserve the installed host's effective paths when migrating host.json. Resolve old implicit defaults before changing the defaults, including HTTP state. Verify unchanged publication records, status paths and checksum sidecars after cutover and rollback. Do not move storage or rewrite records. Test fresh defaults and existing custom and legacy paths. Follow the [host cutover plan](e2-host-cutover-plan.md).
- [ ] Update all global mutex callers and tmpfiles rule in one patch. Verify the staging lock is acquired in the existing order relative to the build lock. Cover build, cleanup, publication, preflight and refresh. Keep the separate per-run locks and candidate/download cache locks.
- [ ] Update machine contracts end to end, including `PIB_IMAGE_INPUT_PREPARATION_PASS`, `PIB_IMAGE_RECIPE_STAGE_SHA256`, `PIB_IMAGE_BUILD_STARTED` and `PIB_IMAGE_BUILD_ALREADY_ACTIVE`. Audit prepare and build lifecycle marker variants, shell and Python literals, and workflow expressions for both producers and readers. Update `PIB_E2_TRUSTED_RECIPE_DIR` and both deadline variables on both sides of the launch boundary. Keep exit codes, retry markers and required tags consistent.
- [ ] Update all readers of `PIB_E2_{RUNS,LOGS,CANDIDATE}_ROOT`, `PIB_E2_IMAGER_BASE_URL` and the HTTP unit environment. Update KVM and docs. Confirm command, variable and label use in actual deployments. Coordinate known callers. A search of connected source cannot establish the absence of private automation.
- [ ] Document and verify the host install steps in the [transition plan](e2-host-cutover-plan.md). The refresh installs sudoers and helpers. Install and restart the HTTP unit separately during cutover. Install and verify the snapshot and selector from root-controlled rendered source before granting sudo access. Keep clean bootstrap and ordinary same-version refresh working.

## Task 3 — Update the new image and verify its consumers

- [ ] Rename image-installed helpers, units, image-owned directories and logs together with `recipe/pib-image.Pifile`, `recipe/pib-render-pifile` and preflight, KVM, SD inspection and first-boot fixtures. Keep ordering, conditions, permission bits and first-boot behavior. Recheck `After=`, `Wants=`, `WantedBy=` and `ExecStart=` wherever a unit name or path changes.
- [ ] Coordinate the current first-boot diagnostics in the PIB 2 checkout. `setup/helpers/pib-boot-evidence.sh` consumes the old unit and log names. `setup/helpers/inspect-sd-firstboot.ps1` pins the inspector commit and hash. Publish the new inspector source first. Verify the pinned commit and hash from the published bytes, update the PIB 2 pin and SHA together, and test the updated inspector against a new image before using it for acceptance. Align the helper README and fixtures with the new names.

## Task 4 — Validation and acceptance

- [ ] Test fresh provisioning and cutover with default and custom paths, including the publication index, existing artifact URLs, rollback and missing-mount refusal. Check that the host preparation skill points to the target defaults and the actual configured paths.
- [ ] Verify LF bytes and final LF for modified Bash files, then use `bash -n` on them, compile changed Python and run `git diff --check`. Inspect rename and literal scans. Run a closing audit of `e2`, `locked`, `variants` and `ci` across active scripts, runtime names, config, workflows, tests and docs. Explain every remaining functional use using the naming decisions above. Confirm all three self-hosted workflows and both registration scripts agree on the label. Confirm current docs and filename links use the target paths.
- [ ] Run targeted checks for current lock rejection, portable rendering, lock budget, CI privilege/startup, workflow dispatch, HTTP readiness/publication, release manifest and first-boot. Use `python3 tests/test-current-recipe-names.py`, `python3 tests/test-portable-builder.py`, `bash tests/test-lock-budget.sh`, `bash tests/test-ci-privilege-wrapper.sh`, `bash tests/test-prepare-worker-startup.sh`, `bash tests/test-ci-prepare-detached.sh`, `bash tests/test-ci-build-resume.sh`, `bash tests/test-render-pifile.sh` (rename from `test-render-locked-pifile.sh`), `bash tests/test-multi-selection.sh`, `bash tests/test-recipe-source-completeness.sh`, `bash tests/test-workflow-dispatch.sh`, `bash tests/test-image-http-publication.sh` and `bash tests/test-release-manifest.sh`. Run KVM tests if KVM is shipped in this revision.
- [ ] Run the [canonical portable-builder suite](portable-builder-validation.md), including GHCR with the renamed argument `recipe/pib-fetch-ghcr-image.py`, Docker load and ARM64 account container fixture in suitable disposable environments. Record exact commands and revision. A missing platform or fixture is an open check.
- [ ] Exercise new preparation, trusted snapshot selection, build, status, cancellation/retry, and unpublished candidate handling on a disposable authorized host. Verify new image first boot separately on authorized hardware. Prove an existing live-style Imager index, icon link, artifact URL and `/healthz` keep working with the renamed service. Record results for host cutover review.
