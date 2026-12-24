# Runner operations

## Register an additional runner

Use `scripts/register-runner.sh` from the directory you cloned this repository into. Run it as the non-root Linux account that will own and run the service. Supply the repository URL, a unique runner name, and a dedicated label. Choose a directory different from every existing runner installation.

The runner token is short-lived and entered only when GitHub's configuration script prompts. In the destination repository, open **Settings → Actions → Runners → New self-hosted runner** and select the matching Linux architecture (ARM64 for the current build host) to view the correct runner setup instructions and token. Enter the repository's temporary token at the prompt; do not paste it into chat or a command. The helper does not take a token parameter. After service installation, verify the exact runner name and custom label in GitHub Settings → Actions → Runners and verify the corresponding systemd unit is active.

## Transfer an existing runner

Use `scripts/transfer-runner.sh` only when intentionally moving one installation. It displays the old repository and runner name from `.runner`, then requires the exact text `MOVE <old-runner-name>` before it stops the service or removes the registration. You need a removal token from the old repository and a registration token from the destination repository. The removal token is typed at a hidden prompt and passed briefly to GitHub's documented `config.sh remove --token` argument because that command has no stdin token interface. It may be visible to local processes during that short interval. The registration token is entered at `config.sh`'s interactive prompt. Neither is written to logs or files.

The helper changes only the installation directory passed with `--directory`. It does not enumerate or remove other local runner installations. A failed transfer can leave that directory unregistered; re-register it with `register-runner.sh` or complete `config.sh` manually in that directory.

## Verify state

```bash
systemctl list-units 'actions.runner.*.service' --all
systemctl status actions.runner.<owner>-<repository>.<name>.service --no-pager --full
```

Verify both local services and GitHub's repository runner list. A green local service does not by itself prove that GitHub has the intended repository, runner name, or labels.

## CI input preparation and recovery

The preparation worker runs as the configured build account in a bounded systemd transient unit
named `pib-e2-prepare-gh-<GitHub run ID>.service`. Its log and exit marker
are stored under `ci-prepare/` in the configured stage directory. Locate that
stage with `python3 scripts/host-settings.py get stage_root` from the checkout. The Actions job follows
the log and checks the exit marker. The worker can continue if the Actions
connection is lost. After GitHub marks the job abandoned, rerun the failed
jobs of the **same** workflow run to attach to that worker or read its result.
A new dispatch has a different run ID and starts a new preparation.

Use `systemctl status pib-e2-prepare-gh-<GitHub run ID>.service` and inspect
the corresponding log and exit marker before retrying. The unit has a six-hour
runtime limit. If the worker failed or its exit marker is missing after the
unit stopped, inspect the log and resolve the cause before starting a new
dispatch. Do not remove active worker files. Preparation logs are retained
for diagnosis and can be reviewed during host storage maintenance.


## Direct worker progress and recovery

Use `bash scripts/build-image.sh RUN_ID VARIANT` as the build account to
start or follow the systemd worker. For a read-only check, use:

```bash
runner=/usr/local/sbin/pib-build-control
sudo -n "$runner" status RUN_ID VARIANT
sudo -n "$runner" tail RUN_ID
```

The matrix log is under `data_root/logs/RUN_ID/matrix.log`. Check the matrix
and variant statuses for `result=PASS` and the variant for `preflight=PASS`.
The worker logs `PIB_IMAGE_RESOURCE_USAGE` for capacity diagnostics. If a build
fails, check its first error and any named `PREFLIGHT_CHECK` failures.

A disconnected observer or a cancelled Actions run can leave the root-owned
systemd worker running. Check the worker status before retrying. With
operator authorization to stop the worker, use `sudo -n "$runner" cancel RUN_ID`
and verify the unit ended and the recorded run status. A stopped unit with
no worker exit marker is reported as `FAIL:125`. The build job gives the
worker its remaining budget within six hours, with five minutes reserved
for publication.

The start can be retried on the same prepared run after `RETRYABLE:LOCK_BUSY`
or an eligible `RETRYABLE:CAPACITY` at seed preflight, before any images
were created. The worker checks for 45 GiB free before seed creation and
30 GiB before each variant. Resolve other terminal build failures and
[fork a new run](release-workflow.md#work-with-immutable-runs). After a
recipe fix, [refresh the trusted snapshot](host-setup.md#refresh-the-installed-ci-helpers)
before forking.

## Runner isolation

Use the `pib-image-builder` label for image builds. A second runner needs its own installation directory and systemd service. Never configure it inside an existing runner directory. Keep self-hosted jobs inaccessible to untrusted pull requests.

## Admission deadlines

Each job passes its absolute worker cutoff through staging and
build admission. The workflow subtracts five minutes from the six-hour job
budget once. A waiting worker reports `PIB_IMAGE_LOCK_WAIT` and exits with code 75
when its cutoff expires. Check the observer and worker status before retrying.
A same-run observer can reconnect to existing work even after its launch budget
has expired.

Preparation verifies the staged recipe digest while holding the stage lock
through worker startup. A changed recipe is rejected with
`PIB_IMAGE_RECIPE_STAGE_CHANGED`. Build admission uses the frozen recipe and takes
the stage lock before the build lock. Older frozen recipes retain their own
implementation. Fork a prepared run after refreshing the trusted snapshot to
use the new recipe.

Keep installed helpers and the trusted recipe snapshot synchronized with the
checkout using the [host refresh procedure](host-setup.md#refresh-the-installed-ci-helpers).
The ARM64 worker was refreshed and passed host preflight on 2026-12-24.
