# Agent instructions

## GitHub Actions workflow operations

- Prefer GitHub's API or `gh` CLI over browser interaction for workflow dispatch, run status, job details, logs, artifacts, and release assets. Use the connected GitHub API integration first when it supports the operation; otherwise use `gh` with the user's authenticated session. Use the browser only when the API/CLI does not expose the needed operation or an interactive GitHub control is required.
- Use `scripts/dispatch-build.sh` for manual image-build dispatches. It targets the default branch and accepts validated build inputs; never put GitHub tokens in arguments, scripts, logs, or chat.
- A dispatch being accepted or queued does not mean the build passed. Follow the run through validation, build, Imager publication, manifest generation, and (when requested) release upload. Report the final state from the run, not from the dispatch response.
- Do not create a public release or tag solely to test release publication unless the user explicitly authorizes that publication. Manual manifest upload requires an existing matching release.
- Never dispatch a duplicate while an equivalent build is active. Check the current workflow run and the self-hosted runner state first.
