# Recipe filename migration

## Scope

Remove the historical `e2` marker from build-time recipe names. Keep installed
service names, paths, lock files, runner labels, environment variables, log
markers and image names unchanged. Preserve all existing prepared runs and
root-owned snapshots byte for byte.

## Names

Start with the active build-time files below. The destination replaces
`pib-e2-` with `pib-`, `pib-build-e2-` with `pib-build-`, and
`pib-blockly-e2-locked.Pifile` with `pib-locked.Pifile`.

| Current name | Proposed name |
| --- | --- |
| `pib-e2-resolve-version` | `pib-resolve-version` |
| `pib-e2-acquire-assets` | `pib-acquire-assets` |
| `pib-e2-acquire-base-os` | `pib-acquire-base-os` |
| `pib-e2-acquire-containers` | `pib-acquire-containers` |
| `pib-e2-acquire-ollama` | `pib-acquire-ollama` |
| `pib-e2-prepare-payload` | `pib-prepare-payload` |
| `pib-e2-prepare-inputs` | `pib-prepare-inputs` |
| `pib-e2-finalize-inputs` | `pib-finalize-inputs` |
| `pib-e2-select-variants` | `pib-select-variants` |
| `pib-e2-render-locked-pifile` | `pib-render-locked-pifile` |
| `pib-e2-set-image-variant` | `pib-set-image-variant` |
| `pib-build-e2-locked-variants` | `pib-build-locked-variants` |
| `pib-blockly-e2-locked.Pifile` | `pib-locked.Pifile` |

The unlocked route has been retired. Image-side files and installed host
helpers retain their names for compatibility.

## Implementation and rollout

1. Inventory callers of each name, including sourced shell files, Pifile
   placeholders, host rendering, tests, manifests and trusted snapshot selection.
   Confirm that the proposed names do not collide. Update current guidance and
   tests with the implementation.
2. First add compatibility to the installed validator, privileged wrapper,
   trusted selector and host checks. Accept either the complete old file set or
   the complete new set. Reject mixed sets, missing files, unsafe paths and
   mismatched hashes. Select only the matching root-owned worker by its known
   name. Keep the existing installed helper paths and lock identities.
3. Test old and new manifests and snapshots, including missing, mixed and
   tampered files. Verify old prepared runs still select their original
   snapshot. Test a new preparation and fork using the new names with fixture
   data. Run the local builder suite and the Docker check on a suitable
   disposable daemon.
4. Arrange an authorized host-helper refresh before enabling the new recipe.
   The host preflight compares installed helper bytes with the checkout.
   Verify the trusted snapshot and host preflight after refresh. Roll back the
   helper versions and checkout together if needed.
5. Rename the active files and update all callers, rendering rules and exact
   manifest sets. Prepare a new run or fork an existing run to freeze the new
   recipe. Validate the build and offline first boot on authorized hardware.
   Do not rewrite old locks, manifests or snapshots.

Keep support for both frozen locked naming schemes while retained prepared runs
need it. The retired unlocked route does not participate in frozen runs.

## Deployment status

The source supports both complete naming schemes for frozen runs. Refresh the
root-owned host helpers and trusted snapshot from the updated checkout before
preparing or starting new runs. Host preflight checks the trusted snapshot and
installed helper versions. This source change does not update a running host.
Retain old snapshots while any prepared run references them.

The unlocked build, payload, rendering and legacy flash entry points were removed.
Use the locked build and run-specific flash interlock for new artifacts.
