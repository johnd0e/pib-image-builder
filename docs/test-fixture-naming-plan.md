# Test Fixture Naming Implementation Plan

**Status:** Rename implemented. The Docker-backed GHCR check passed on an isolated containerd-snapshotter daemon on 2026-12-24. See [the recorded results](portable-builder-validation.md#ghcr-docker-load-acceptance-2026-12-24). The optional portable-account container check remains separate.

At base `ff92287`, all 36 renamed files retained their Git blob and executable mode. The original and renamed shell suites and workflow-dispatch check passed in Ubuntu WSL x86_64. All renamed files were LF-only and passed `bash -n`.

The local Python suites for portable builder, KVM transfer, manifest export, obsolete cleanup, publication replacement and GHCR recovery passed. The Docker-backed `tests/test-ghcr-docker-load.py` and the optional portable-account container check were not run because Docker is unavailable in this environment. No workflow was dispatched.

The old shortcut-test references mentioned below were absent in the current parity document. Current callers were updated; historical command records retain their original names.


> Use the checkboxes as review checkpoints. This plan covers one local part of the naming backlog.

**Goal** — Remove the redundant `e2` marker from the shell recipe test filenames while keeping their checks and discovery intact.

**Scope** — Implement the test-fixture slice of [Simplify redundant builder names](backlog.md#simplify-redundant-builder-names). At `99aeab1` there are 36 matching fixtures. Keep their descriptive suffixes. The resulting names are `tests/test-<subject>.sh`. Keep the workflow-dispatch check separate and the portable-account check available with its required image argument.

**Excluded contracts** — Leave recipe files, provisioning and installed helpers, runner labels, workflow names and job identifiers, image paths and systemd services, environment and log interfaces, prepared runs, build artifacts and release identifiers outside this pass. Those names require a separate compatibility review. No worker refresh, image build, workflow dispatch, or publication is part of this plan.

## 1. Confirm the rename boundary

- [x] Record `git rev-parse --short HEAD` and `git status --short`. Run `git ls-files 'tests/test-*.sh'` and `git grep -n -E 'tests/test-e2-|Run E2 recipe checks'`. Capture the old file list and each source file's raw Git hash and executable mode. Verify a one-to-one mapping from each `tests/test-e2-<suffix>.sh` to `tests/test-<suffix>.sh`, with no existing destinations. Audit the fixture bodies for filename-dependent calls or sourced fixtures and prove the move has no effect on runtime.
- [x] In a supported local Linux environment, run the current recipe suite and `bash tests/test-workflow-dispatch.sh` from the checkout root. Use `set -euo pipefail` and verify the old glob has the expected number of files before running it. Save exact commands and outcomes. Compare any local environment failures against this baseline before evaluating the rename.

**Checkpoint** — The fixture set, name map, callers, and pre-change test outcomes are available.

## 2. Rename and update discovery as one change

- [x] Rename the tracked shell fixtures using Git-aware moves. For example, `tests/test-e2-cerebra-shortcut.sh` becomes `tests/test-cerebra-shortcut.sh`. Keep file bytes, executable bits, assertions and literal runtime paths.
- [x] Replace the old shell-suite loop in `.github/workflows/pib-image-builder.yml` under `jobs.validate` with the following. Both exceptions already have explicit invocations with their own prerequisites. Keep the existing workflow-dispatch invocation directly after the loop and the Python commands and job dependencies intact. Update the validation step's display name to `Run builder checks`.

  ```bash
  for check in tests/test-*.sh; do
    case "$check" in
      tests/test-portable-account-container.sh|tests/test-workflow-dispatch.sh) continue ;;
    esac
    bash "$check"
  done
  ```
- [x] Update `AGENTS.md` and `docs/maintaining-image-recipe.md` to point to the shell-suite command in `docs/portable-builder-validation.md`. Put the workflow's loop in that guide and keep its existing explicit invocations of the workflow-dispatch check and portable-account check. Update both references to the shortcut test in `docs/installer-parity.md` while keeping the cited recipe helper paths. Check the command in `docs/portable-builder-and-shared-cache-plan.md`; update it if still presented as a runnable instruction, or identify it explicitly as historical if that section records past verification.

**Checkpoint** — The workflow and current documentation discover the renamed group. Fixture contents and repository runtime entry points are byte-identical to their pre-change versions.

## 3. Validate equivalence and scope

- [x] Compare old and new names, raw hashes and executable modes one for one. Inspect rename detection and whitespace with `git diff --find-renames=100% --summary HEAD` and `git diff --check HEAD`. Inspect the workflow diff and confirm the only workflow changes are the test glob and validation step label. Search tracked sources for old path references and resolve any remaining current caller; an explicitly historical reference is acceptable.
- [x] Verify every renamed script has no CR byte and ends in LF. Run `bash -n` on each renamed fixture. From the repository root run the same shell baseline against the new glob, with the two named exclusions, an expected fixture count of 36 at the baseline revision, and early exit on failure. Confirm each excluded script is still handled at its existing entry point. Run `bash tests/test-workflow-dispatch.sh` again.
- [ ] Run the Python commands in `.github/workflows/pib-image-builder.yml` under the validation step in a compatible local environment, including `python3 tests/test-ghcr-docker-load.py` only with a disposable Docker daemon suitable for the documented fixture. Also run the GHCR recovery suite identified by `docs/portable-builder-validation.md`. Record exact outcomes and leave unavailable checks marked pending. Avoid dispatching a workflow to substitute for missing local prerequisites.

**Acceptance** — Every old fixture maps to exactly one new fixture of identical bytes and mode, all current repo references resolve, the local renamed suite covers the same cases, and the validation job and operator instructions use the same test group. Record the runtime naming work as still open in the handoff.
