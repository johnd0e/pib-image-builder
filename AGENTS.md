# Agent instructions

## Source of truth and validation

- Use [recipe maintenance](docs/maintaining-image-recipe.md) to compare the
  pinned installer with the image recipe. See [installer parity](docs/installer-parity.md)
  for intentional differences and [architecture](docs/architecture-image-build.md)
  for the build-route decision. Historical experiments do not establish current acceptance.
- Keep Bash scripts LF-only with a final LF. Check stored bytes and run `bash -n`
  after editing through Windows or a text API.
  Run `python3 scripts/check-bash-line-endings.py` to check the stored Bash
  bytes, including extensionless scripts. It reads the Git index, so stage
  the intended changes before checking them and preserve unrelated staged work. Run the workflow's local checks
  before publishing. Follow [portable builder validation](docs/portable-builder-validation.md)
  for the shell suite, separate checks and Python suites, including the Docker-backed GHCR check.
- Inspect physical SD cards read-only through the guarded inspection helper.
  Verify the device identity and NVMe root first. Do not write, reboot, or run
  physical acceptance without operator authorization. See [host setup](docs/host-setup.md).
- Preserve unrelated changes. Record actual test results and distinguish static
  checks from physical acceptance.

## GitHub Actions workflow operations

- Prefer GitHub's API or `gh` CLI over browser interaction for workflow dispatch, run status, job details, logs, artifacts, and release assets. Use the connected GitHub API integration first when it supports the operation; otherwise use `gh` with the user's authenticated session. Use the browser only when the API/CLI does not expose the needed operation or an interactive GitHub control is required.
- Follow the [PIB image-builder workflow skill](skills/pib-image-builder-workflow/SKILL.md) for publication and completion checks.
- Use `scripts/dispatch-build.sh` for manual image-build dispatches. It targets the default branch and accepts validated build inputs; never put GitHub tokens in arguments, scripts, logs, or chat.
- A dispatch being accepted or queued does not mean the build passed. Follow the run through validation, build, Imager publication, manifest generation, and (when requested) release upload. Report the final state from the run, not from the dispatch response.
- Do not create a public release or tag solely to test release publication unless the user explicitly authorizes that publication. Manual manifest upload requires an existing matching release.
- Never dispatch a duplicate while an equivalent build is active. Check the current workflow run and the self-hosted runner state first.

## Commit and publication policy

- Commit routine changes directly to `main` and push them after the applicable local checks pass. Use a short, descriptive commit message.
- Create a pull request only when the user requests one or repository protection requires review. If direct push is rejected by a branch rule, report the rule and use the required review path.
- Preserve unrelated work and never force-push. Check the remote tip before publishing and resolve concurrent changes without overwriting them.

## One-off scripts

- Put temporary, task-specific scripts in the ignored root directory .scratch/.
- Put reusable tools in scripts/ and their checks in tests/. Review and move
  a script out of .scratch/ before committing it if it becomes reusable.
- Never store credentials or private keys in .scratch/ or the repository.

## Existing working changes

- When a repository has uncommitted changes, inspect the diff, staged files,
  untracked files and relevant history before starting work. Explain the findings
  to the user. Work in the existing checkout unless there is a concrete reason
  to isolate work.
- Identify the purpose and readiness of each change. Complete and validate work
  within the authorized scope, then commit coherent, ready changes. Preserve
  unrelated or unfinished work and report anything that remains.
- Do not discard, overwrite or silently bypass existing changes.
