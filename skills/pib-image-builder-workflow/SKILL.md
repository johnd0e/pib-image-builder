---
name: pib-image-builder-workflow
description: Dispatch and monitor manual image builds, and verify tag-triggered release builds and Imager manifest publication.
---

# PIB image-builder workflow

Use this skill when an operator or agent needs to start an image build, inspect an Actions run, or verify a release manifest.

## Manual dispatch

1. Confirm no equivalent build is already active. The build job uses one self-hosted runner and a shared concurrency group; do not dispatch a duplicate while it is occupied.
2. Before spending a build slot, run the read-only **Inspect PIB image build host** workflow from the selected repository's default branch and verify the host is on the configured root device and storage filesystems, its free space meets the selected run's capacity gate, `RUNNER_CHECK=PASS`, and the installed wrapper hash matches the default-branch revision. The runner being online and idle proves only that it can accept a job. If capacity is short, inspect the failed runs and use only the guarded cleanup path in [host setup](../../docs/host-setup.md#recover-space-from-failed-build-runs); then inspect again. If the wrapper is stale, follow [host setup](../../docs/host-setup.md#refresh-the-installed-ci-helpers) and inspect again. Do not dispatch a build as a diagnostic when a known preflight gate will reject it.
3. From a checkout of `pib-image-builder`, use [`scripts/dispatch-build.sh`](../../scripts/dispatch-build.sh). The helper calls GitHub through the authenticated `gh` CLI/API and resolves the selected repository's default branch.
4. Supply exactly one input source:
   - `--version vX.Y.Z` to prepare immutable inputs from matching backend and Cerebra tags, then build;
   - `--run-id RUN_ID` to build an existing prepared run;
   - `--fork-run-id RUN_ID` to fork a prepared run into a new immutable run before building.
5. Choose `--variants NAME[,NAME...]` from `pib4advanced`, `pib4edu`, `pib5advanced`, `pib5edu`, or `pib5museum`. Use `all` for every variant. The default is `pib4edu,pib5edu`. All selected images appear in one manifest. `--variant` remains an alias.
6. Add `--publish-manifest` only when a matching stable release already exists and the manifest should be uploaded there. This does not create a release or change release notes.

Examples:

```bash
scripts/dispatch-build.sh --version v0.7.19 --variants pib4edu,pib5edu
scripts/dispatch-build.sh --run-id 20261211T223126Z-v0.7.19-80678 --variant pib5edu
scripts/dispatch-build.sh --fork-run-id 20261211T223126Z-v0.7.19-80678 --variant pib5edu
scripts/dispatch-build.sh --version v0.7.19 --variants pib4edu,pib5edu --publish-manifest
```

The fourth example requires an existing release tagged `v0.7.19`. Never create a public release solely for a test without the operator's explicit authorization.

## Monitor and verify

Prefer the GitHub API integration for read-only inspection. If it does not expose a required operation, use `gh` rather than the browser:

```bash
repo=OWNER/REPOSITORY
default_branch="$(gh repo view "$repo" --json defaultBranchRef --jq .defaultBranchRef.name)"
gh run list --repo "$repo" --workflow .github/workflows/pib-image-builder.yml --event workflow_dispatch --branch "$default_branch" --limit 5
gh run view RUN_ID --repo "$repo" --json databaseId,displayTitle,event,status,conclusion,headSha,jobs,url
gh run view RUN_ID --repo "$repo" --log
```

Check the selected run's commit and inputs, confirm `validate` passed, then follow `build` through immutable-run fork/preparation, image preflight and hash verification, Imager LAN publication, manifest generation, and optional release upload. A dispatch accepted or queued is not a successful build. Report the terminal conclusion and the furthest completed stage. Do not retry until the prior run is terminal and any host-side session has been checked.

If the dedicated runner is online but direct SSH to the Pi is unavailable, use the read-only **Inspect PIB image build host** workflow. Set `run_id` to include the root wrapper's status and log tail. This diagnostic is read-only and does not replace helper deployment or cleanup.

Prefer the GitHub API integration to dispatch this inspection when available. Otherwise, `gh` can run it without the browser. Use the web UI only when neither API route can perform the operation:

```bash
repo=OWNER/REPOSITORY
default_branch="$(gh repo view "$repo" --json defaultBranchRef --jq .defaultBranchRef.name)"
gh workflow run .github/workflows/inspect-build-host.yml --repo "$repo" --ref "$default_branch" --field run_id=RUN_ID
gh run list --repo "$repo" --workflow .github/workflows/inspect-build-host.yml --event workflow_dispatch --branch "$default_branch" --limit 5
gh run view RUN_ID --repo "$repo" --log
```

A runner inspection reports Pi state at its recorded time; it does not prove that the workstation can connect over SSH. Keep those conclusions separate when reporting status. The inspection workflow is gated to the default branch and must not be dispatched from a pull-request ref.

## Release-triggered build

Pushing a stable `vX.Y.Z` tag triggers the automatic `pib4edu,pib5edu` path. Confirm the Actions run is a `push` event on that tag, that it builds that version, and that it uploads the generated Imager manifest asset. The workflow creates the release if needed. Verify any existing release title and body remain unchanged. The manifest's direct image URL is served by the always-on build-host LAN service; it is not a public GitHub-hosted image download.

## Publication completion

- When the user requests publication, follow the workflow through the GitHub Release. Verify that the release contains the manifest and that its entries match every requested variant. A successful build or a local manifest alone does not complete publication.
- Manual builds default to `publish_manifest=false`. If the matching release does not exist, use **Publish existing images** when release creation is authorized. Verify the resulting release asset and report any blocker explicitly.
- When the user needs a shared LAN catalog for separately built variants, use `publish-combined` as described in the [combined LAN procedure](../../docs/release-workflow.md#publish-a-combined-lan-catalog-from-separate-runs). Verify the entries in `/os-list.json` and the availability of each image URL from the LAN. Normal publication replaces the catalog.

## Authentication and safety

- Use the already authenticated `gh` session; never accept or pass a GitHub token as a script parameter, command argument, saved file, or chat message.
- Prefer API/CLI for dispatch and run inspection. Use GitHub's web UI only when the API/CLI cannot perform the required operation.
- Do not dispatch workflows from PR branches. The workflow build job is restricted to trusted version-tag pushes and manual dispatches on the default branch. Pull requests run validation only.
- Do not run untrusted pull-request code on the self-hosted build host.

Before changing host settings or cache policy, follow [portable host setup](../../docs/portable-builder.md). Shared cache eviction is independent of failed-build cleanup; preview it with `bash scripts/pib-cache.sh prune` and explicit limits. Prepared runs remain usable after cache eviction.

## Publish already built images

Use **Publish existing images** on the default branch to publish verified
candidates without rebuilding. Supply the stable version and comma-separated
variants. Set `combined=true` for one manifest containing the whole set. If multiple published runs match, supply the immutable run IDs.
See the [release guide](../../docs/release-workflow.md#publish-existing-images)
for permissions and existing-asset behavior. Follow the workflow to completion
and verify the release assets.

For separate completed builds, dispatch explicitly rather than rebuilding:

```bash
gh workflow run publish-existing-images.yml --repo OWNER/REPO --ref main \
  -f version=vX.Y.Z -f variants=pib4edu,pib5edu -f combined=true
```

Supply `run_ids` when more than one candidate matches. This publishes the release asset without changing the current LAN catalog. Verify both entries in the downloaded manifest.


When an explicitly requested shared LAN catalog must include separate runs,
follow [the combined LAN procedure](../../docs/release-workflow.md#publish-a-combined-lan-catalog-from-separate-runs).
Use `publish-combined` with the requested version, variants and source run IDs.
Verify the current catalog and each image URL. A later normal publication
replaces that catalog. Verify the GitHub Release separately if requested.
