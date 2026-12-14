---
name: pib-image-builder-workflow
description: Dispatch and monitor manual image builds, and verify tag-triggered release builds and Imager manifest publication.
---

# PIB image-builder workflow

Use this skill when an operator or agent needs to start an image build, inspect an Actions run, or verify a release manifest.

## Manual dispatch

1. Confirm no equivalent build is already active. The build job uses one self-hosted runner and a shared concurrency group; do not dispatch a duplicate while it is occupied.
2. Before spending a build slot, run the read-only **Inspect PIB image build host** workflow and verify the host is on the expected NVMe root, its free space meets the selected run's capacity gate, `RUNNER_CHECK=PASS`, and the installed wrapper hash is current or will be refreshed by the selected workflow revision before the capacity gate. The runner being online and idle proves only that it can accept a job. If capacity is short, inspect the failed seed runs and use only the guarded cleanup path in [host setup](../../docs/host-setup.md#recover-space-from-failed-seed-runs); then inspect again. If the wrapper is stale and the selected workflow does not hash-verify and refresh it before building, follow [host setup](../../docs/host-setup.md#refresh-the-installed-ci-helpers) and inspect again. Do not dispatch a build as a diagnostic when a known preflight gate will reject it.
3. From a checkout of `pib-image-builder`, use [`scripts/dispatch-build.sh`](../../scripts/dispatch-build.sh). The helper calls GitHub through the authenticated `gh` CLI/API and fixes the ref to the default branch `main`.
4. Supply exactly one input source:
   - `--version vX.Y.Z` to prepare immutable inputs from matching backend and Cerebra tags, then build;
   - `--run-id RUN_ID` to build an existing prepared run;
   - `--fork-run-id RUN_ID` to fork a prepared run into a new immutable run before building.
5. Choose `--variant pib4advanced|pib4edu|pib5advanced|pib5edu|pib5museum|all`. The default is `pib5edu`.
6. Add `--publish-manifest` only when a matching stable release already exists and the manifest should be uploaded there. This does not create a release or change release notes.

Examples:

```bash
scripts/dispatch-build.sh --version v0.7.19 --variant pib5edu
scripts/dispatch-build.sh --run-id 20261211T223126Z-v0.7.19-80678 --variant pib5edu
scripts/dispatch-build.sh --fork-run-id 20261211T223126Z-v0.7.19-80678 --variant pib5edu
scripts/dispatch-build.sh --version v0.7.19 --variant pib5edu --publish-manifest
```

The fourth example requires an existing release tagged `v0.7.19`. Never create a public release solely for a test without the operator's explicit authorization.

## Monitor and verify

Prefer the GitHub API integration for read-only inspection. If it does not expose a required operation, use `gh` rather than the browser:

```bash
gh run list --workflow .github/workflows/pib-image-builder.yml --event workflow_dispatch --branch main --limit 5
gh run view RUN_ID --json databaseId,displayTitle,event,status,conclusion,headSha,jobs,url
gh run view RUN_ID --log
```

Check the selected run's commit and inputs, confirm `validate` passed, then follow `build` through immutable-run fork/preparation, image preflight and hash verification, Imager LAN publication, manifest generation, and optional release upload. A dispatch accepted or queued is not a successful build. Report the terminal conclusion and the furthest completed stage. Do not retry until the prior run is terminal and any host-side session has been checked.

If the dedicated runner is online but direct SSH to the Pi is unavailable, use the read-only **Inspect PIB image build host** workflow. Set `run_id` to include the root wrapper's status and log tail. This diagnostic is read-only and does not replace helper deployment or cleanup.

Prefer the GitHub API integration to dispatch this inspection when available. Otherwise, `gh` can run it without the browser. Use the web UI only when neither API route can perform the operation:

```bash
gh workflow run .github/workflows/inspect-build-host.yml --repo johnd0e/pib-image-builder --ref main --field run_id=RUN_ID
gh run list --repo johnd0e/pib-image-builder --workflow .github/workflows/inspect-build-host.yml --event workflow_dispatch --branch main --limit 5
gh run view RUN_ID --repo johnd0e/pib-image-builder --log
```

A runner inspection reports Pi state at its recorded time; it does not prove that the workstation can connect over SSH. Keep those conclusions separate when reporting status.

## Release-triggered build

A published non-prerelease GitHub Release with a stable `vX.Y.Z` tag triggers the automatic `pib5edu` path. Confirm the resulting Actions run is a `release` event on the tag, that it builds that version, and that it uploads exactly the generated Imager manifest asset. Verify the release title and body remain unchanged. The manifest's direct image URL is served by the always-on build-host LAN service; it is not a public GitHub-hosted image download.

## Authentication and safety

- Use the already authenticated `gh` session; never accept or pass a GitHub token as a script parameter, command argument, saved file, or chat message.
- Prefer API/CLI for dispatch and run inspection. Use GitHub's web UI only when the API/CLI cannot perform the required operation.
- Do not dispatch workflows from PR branches. The workflow build job is restricted to the default branch, trusted stable release events, and manual dispatches on `main`.
- Do not run untrusted pull-request code on the self-hosted build host.
