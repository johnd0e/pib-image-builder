---
name: pib-image-builder-workflow
description: Dispatch and monitor image builds and verify LAN and GitHub Release publication.
---

# PIB image-builder workflow

Before development, identify the intended checkout and upstream. Check `git worktree list` in each related clone, including worktrees outside `C:\Repos`. Inspect `git-common-dir`, fetch and push remotes, and local-path remotes to identify related copies. Compare relevant branches and status with freshly fetched `origin/main`. Preserve dirty or unpushed work and identify the checkout used for the task. Follow [AGENTS.md](../../AGENTS.md) for direct integration into `main` and the conditions requiring a PR.

1. Identify the repository, requested immutable input or version, variants and
   publication outcome. Check the active Actions runs and detached worker
   status before dispatch or retry. Keep untrusted pull requests off the
   self-hosted runner.
2. Check host readiness for a new build using
   [host checks](../../docs/host-setup.md#verify-the-build-host). If SSH is
   unavailable, use **Inspect PIB image build host** on the default branch
   and read the reported check results. Resolve known capacity or stale-helper
   failures before launching a build. Use only the documented
   [cleanup](../../docs/host-setup.md#recover-space-from-failed-build-runs) or
   [refresh](../../docs/host-setup.md#refresh-the-installed-ci-helpers).
3. Use [`scripts/dispatch-build.sh`](../../scripts/dispatch-build.sh) for
   [manual builds](../../docs/release-workflow.md#manual-builds). Use the
   GitHub API integration for supported workflow operations and authenticated
   `gh` otherwise. Keep credentials out of arguments, files, logs and chat.
   Dispatch only on the default branch. For a stable-tag build check the
   tag and commit against the [release guide](../../docs/release-workflow.md#stable-tag-builds).
   Public tag or release creation solely for a test requires explicit
   authorization.
4. Follow the exact run to a terminal conclusion. Check validation,
   preparation or prepared-run selection, variant preflight and build status,
   candidate identities and the requested publication stages. If a workflow
   failed or was cancelled, read the
   [worker status and logs](../../docs/runner-operations.md#direct-worker-progress-and-recovery)
   before starting another run.
5. Verify each requested outcome using the
   [manifest guide](../../docs/release-workflow.md#use-the-imager-manifest).
   For LAN use, check the selected catalog entries and image URLs from the
   LAN. For a release, verify the uploaded asset and its contents for all
   requested variants. Follow [existing-image export](../../docs/release-workflow.md#publish-existing-images)
   to release verified candidates without building, or
   [combined LAN publication](../../docs/release-workflow.md#publish-a-combined-lan-catalog-from-separate-runs)
   when separate runs must appear in one current LAN catalog. Report the
   immutable run ID, terminal state, completed outcomes and any blocker.

After integration, verify the change on `origin/main` and reconcile task-owned branches, worktrees and clones. For PRs, compare the last integrated head and resulting change with current tips, including after squash or rebase. Before removing a clone, check unique refs and tags, detached HEAD, stashes, staged, working, untracked and ignored files, and dependent worktrees. Preserve and verify unique data outside the removal path.

Within the authorized cleanup scope, use `git worktree remove` and `git branch -d` for clean integrated work. Use `git branch -D` only for a specifically verified squash/rebase branch with no unique work. Before deleting a remote branch, verify the push repository, current SHA, open PRs and dependencies. Keep canonical, active, dirty or uncertain copies and report their paths and reasons. Never force-remove worktrees.
