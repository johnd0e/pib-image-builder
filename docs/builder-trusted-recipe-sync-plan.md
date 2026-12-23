# Trusted recipe synchronization plan

## Existing decision

Use one current recipe from the fixed repository's main branch for newly prepared operations. Fail closed if its freshness cannot be established. Existing prepared runs use their installed immutable root-owned snapshot. Keep host helper upgrades on the existing administrative path.

scripts/install-trusted-recipe.py installs content-addressed snapshots today; the administrative helper selects them. scripts/prepare-run.sh still stages the checked-out recipe. The missing contract is a single admitted transaction binding an upstream revision, validated snapshot and the recipe used by preparation. Comparing heads before obtaining locks would leave a check-to-use gap.

## Implementation

1. Add an administrator-installed helper via scripts/bootstrap-pib-e2-host-install.sh and scripts/update-pib-e2-host-helpers-install.sh. Use a fixed remote and ref, bounded fetch, a root-owned temporary work area, sanitized process configuration, and no caller-provided repository or path. Read the recipe tree from the resolved commit, rejecting unsupported file types and malformed or incomplete trees. Reuse snapshot validation, keeping the manual source-path installer administrative.
2. Give the privileged preparation entry point a fixed synchronization action under the admission locks from the [builder admission plan](builder-admission-plan.md). Atomically select the current commit and snapshot after validation. On unchanged main verify the existing snapshot and skip reinstall. On any failure leave the prior selection intact and deny this new preparation. Pass the selected identity explicitly to the preparation worker and build provenance. Never execute an updater from the downloaded recipe.
3. Route ordinary new preparation and forks that adopt the current recipe through this entry point. In scripts/prepare-run.sh and recipe/pib-e2-fork-prepared-run, specify the difference between reusing an existing prepared ID, forking compatible frozen inputs, and preparing anew when a changed contract requires inputs absent from the source run. Prevent tag-triggered workflows from supplying their checkout as the trusted recipe.
4. Update docs/runner-operations.md and docs/deploy-builder.md with branch/workflow controls, fail-closed behavior, rollback via protected upstream correction, and an operator recovery path for damaged local state.

## Tests and acceptance

Use a local fixed fixture Git mirror and injected network failures in a disposable environment. Cover unchanged main, changed main, unavailable remote, unsafe tree, failed install before activation, same recipe at different commits, old prepared run and incompatible fork. Assert log ordering across admission and sync failure and byte stability for the old snapshot. Extend tests/test-e2-ci-prepare-detached.sh, tests/test-e2-ci-privilege-wrapper.sh, tests/test-e2-recipe-source-completeness.sh and tests/test-portable-builder.py. Verify branch and workflow settings through an authorized administrative review before enabling automation.

## Dependencies

Complete worker admission first. Bring the administrator and runner account boundary into effect before granting synchronization to the active self-hosted worker. Keep the fixed repository and protected main decision. Host policy for non-fast-forward upstream history should default to rejecting it pending administrator review.
