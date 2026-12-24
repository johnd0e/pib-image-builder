# Builder Serialization Check Results

## Live observation

At 2026-12-23 23:10 UTC, strict pinned SSH verified `pib`, ARM64, root `/dev/nvme0n1p2` and PARTUUID `33b0dc54-02`. The stage and data settings matched the documented paths. The stage lock was a regular file owned by `pib:pib` (mode 0644, device 66306, inode 3183616). The build lock was a regular file owned by `root:pib` (mode 0660, device 29, inode 6).

`systemctl list-units --all --type=service` filtered to preparation and build units showed no matching units. `lslocks -o COMMAND,PID,TYPE,MODE,PATH --notruncate` showed no stage or build lock in this sample. No lock was opened or acquired to test this. The result is a snapshot, subject to visibility limits.

`sha256sum /usr/local/sbin/pib-e2-ci-runner-privileged` returned `f97282dc1227a539b3415f7a1fdf46a6f764339bb7d9f43c903b0613c369680`. This is the installed hash; a comparison against the trusted rendered helper was not performed. The source checkout was `15c9da5`.

## Source review

- The prepare preflight and the build step set a 600-second lock-wait cap. `scripts/check-build-host.sh` applies the 300-second publication reserve only when `PIB_E2_JOB_DEADLINE_EPOCH` is supplied. The prepare preflight does not receive that variable. The build step does.
- `scripts/prepare-run.sh` takes the stage lock first and a shared build lock second. It defaults its wait cap and job deadline to 21,600 seconds. The prepare workflow does not pass an absolute job deadline, so this is not tied to elapsed time remaining in that Actions job. The build worker takes the stage lock shared and the build lock exclusively in `recipe/pib-build-e2-locked-variants`.
- The privileged build wrapper sets the 600-second limit for the detached worker. A lock-wait exit 75 becomes `RETRYABLE:LOCK_BUSY`. Observer exit does not stop that worker. Preparation and build can reconnect to existing work through their respective status paths.
- The separate 600-second lock in the maintenance wrapper serves a different operation. Review it independently of the normal build queue.

## What remains to verify after implementation

No artificial lock contention, service stop, cancellation, build dispatch, or fault injection was performed on the live worker. The source review and local fixtures are enough to establish the existing 600-second cap; reproducing that timeout on a separate host would add no useful evidence. The implementation direction is recorded in the [admission plan](builder-admission-plan.md). After implementation, controlled local fixtures should cover deadline propagation, simulated time beyond the old cap, continuation after lock release, safe expiry and lock order. The backlog also requires concurrency, cancellation, failure, lock release, recovery and duplicate-prevention checks on a separately authorized disposable worker; these can use short waits rather than a ten-minute lock hold. The live snapshot alone does not establish behavior under contention.

## Checkout review at `ff0ccf9`

Reviewed the Windows checkout with JCodeMunch and local source inspection. The earlier live observations above remain tied to their recorded revision.

| Phase | Current budget and reconciliation |
| --- | --- |
| Runner preflight | `scripts/check-build-host.sh` starts with a 600-second wait cap. It applies the 300-second publication reserve only when `PIB_E2_JOB_DEADLINE_EPOCH` is passed. The prepare preflight step does not pass that variable, so it currently uses the 600-second cap alone. |
| Staging | `scripts/prepare-run.sh` takes the stage lock exclusively before the shared build lock. Without `PIB_E2_JOB_DEADLINE_EPOCH`, it defaults both the job deadline and wait cap to 21,600 seconds. The prepare workflow has a six-hour job timeout but does not pass its absolute deadline to staging. |
| Prepared inputs and forks | `recipe/pib-e2-prepare-inputs` and `recipe/pib-e2-fork-prepared-run` take the shared stage lock before the shared build lock. |
| Detached build | `recipe/pib-build-e2-locked-variants` takes the shared stage lock before the exclusive build lock. The privileged wrapper starts the runtime deadline before launching the transient unit and supplies a 600-second cap. It records worker exit 75 as `RETRYABLE:LOCK_BUSY`. Status reconciliation can return `FAIL:125` when a start marker remains and no terminal record can be recovered. |

Source queries: `rg -n 'LOCK_WAIT_MAX_SECONDS|PUBLICATION_RESERVE|RETRYABLE:LOCK_BUSY|FAIL:125' scripts recipe .github/workflows/pib-image-builder.yml` and `rg -n 'deadline|LOCK_WAIT|lock_wait|lock-wait' scripts/check-build-host.sh scripts/prepare-run.sh recipe/pib-e2-ci-runner-privileged`.

The host preflight fixture checks for the timeout marker. The privilege-wrapper fixture checks marker handling and a stubbed exit 75, and the resume fixture models retryable worker state. These assertions establish source-level behavior and status handling, not real elapsed-time behavior. All five shell fixtures and the Python suite now pass in Ubuntu WSL 26.04.1 x86_64 at `d4ca57e`, as recorded below. A future implementation should use controlled time or short waits. A ten-minute lock-holding test is not required. Disposable-worker lifecycle cases remain pending after implementation.

The preparation workflow has a 360-minute Actions timeout and no propagated absolute job deadline. The detached preparation unit has its own 21,600-second runtime. The staging script releases its locks before the detached unit starts, so staging and detached admission are separate phases today. The build workflow sets a 300-second publication reserve in its own deadline and passes the remaining runtime to the privileged worker wrapper.

## Local synthetic fixture baseline at `ff0ccf9`

Five existing fixture scripts passed from the Windows checkout under Git Bash. These tests use source assertions, temporary directories and command stubs. They did not contact the Pi, use the production runner, acquire production locks, start systemd workers, or modify recipes.

The repository Bash instructions say to use the installed Git Bash when WSL Linux utilities fail. At this baseline, the Ubuntu 26.04.1 Rust Coreutils hard-linked payload was empty, so external commands failed and the fixture suite was run with Git Bash. The package was later restored to version 0.10.0-1ubuntu2~26.04.2. The post-repair WSL results follow below. This is a local synthetic baseline for source assertions and stubbed status handling; no real ten-minute lock wait was needed.

```powershell
& 'C:\Program Files\Git\bin\bash.exe' -lc 'set -euo pipefail; cd /c/Repos/pib-image-builder; test "$(pwd)" = /c/Repos/pib-image-builder; mkdir -p ../../CodexTemp/tmp; export TMPDIR=../../CodexTemp/tmp; checks=(tests/test-e2-self-healing-build-host.sh tests/test-e2-ci-build-resume.sh tests/test-e2-ci-prepare-detached.sh tests/test-e2-ci-privilege-wrapper.sh tests/test-e2-prepare-worker-startup.sh); for check in "${checks[@]}"; do test -f "$check"; done; printf "Repository: %s\nChecks: %s\n" "$PWD" "${#checks[@]}"; for check in "${checks[@]}"; do printf "\n=== %s ===\n" "$check"; bash "$check"; done'
```

All five passed: `test-e2-self-healing-build-host.sh`, `test-e2-ci-build-resume.sh`, `test-e2-ci-prepare-detached.sh`, `test-e2-ci-privilege-wrapper.sh`, and `test-e2-prepare-worker-startup.sh`. They used source checks and stubs, not a held lock or real ten-minute wait.

## Post-repair Ubuntu WSL baseline at `d4ca57e`

After reinstalling `rust-coreutils` 0.10.0-1ubuntu2~26.04.2, package verification was clean and direct execution of `ls`, `printf`, `echo` and `true` through WSL succeeded. The five shell fixture scripts and `tests/test-portable-builder.py` were then run in Ubuntu 26.04.1 LTS on x86_64. All five shell scripts passed. The Python suite ran 28 tests and passed.

The WSL checkout is mounted at `/mnt/c/Repos/pib-image-builder`. These tests use temporary fixture data and stubs. The Python cache tests operate only under their test temporary directories. This is local Linux test evidence. It does not establish ARM64, real worker or systemd lifecycle behavior.

~~~bash
set -euo pipefail
cd /mnt/c/Repos/pib-image-builder
for check in \
  tests/test-e2-self-healing-build-host.sh \
  tests/test-e2-ci-build-resume.sh \
  tests/test-e2-ci-prepare-detached.sh \
  tests/test-e2-ci-privilege-wrapper.sh \
  tests/test-e2-prepare-worker-startup.sh; do
  printf '=== %s ===\n' "$check"
  /bin/bash "$check"
done
/usr/bin/python3 tests/test-portable-builder.py
~~~

## Local admission candidate, 2026-12-24

The separate candidate worktree starts at ff92287. It propagates the effective
worker cutoff from both Actions jobs, shares deadline and lock handling across
staging and workers, and checks the staged recipe digest under a held lock
before starting preparation. The publication reserve is deducted once in the
workflow. Existing frozen recipes keep their original code.

Ubuntu WSL x86_64 passed all `tests/test-e2-*.sh`, including the new lock
budget and preparation gate fixtures, and `tests/test-workflow-dispatch.sh`.
The lock fixture uses real temporary flock files and a controlled clock to
cross 600 seconds and test expiry. The gate fixture checks matching and
changed recipes and an expired deadline. The 28 portable-builder tests and
the local KVM, export, cleanup and publication replacement Python suites
passed. Bash syntax checks passed for the changed scripts.

The Docker-backed GHCR check was not run because it loads and removes an image
on the selected Docker daemon. At that point the candidate had not run on the Pi or through
Actions or systemd. The read-only SSH assessment verified hostname pib,
aarch64, root /dev/nvme0n1p2 and PARTUUID 33b0dc54-02. The pib account belongs
to sudo and docker groups. Further read-only probes timed out on port 22, so
an existing isolated test boundary remains unverified. No Pi test was started.


## ARM64 synthetic smoke, 2026-12-24

The pinned SSH host was pib, aarch64, root /dev/nvme0n1p2 and PARTUUID
33b0dc54-02. No active preparation or build unit appeared in the immediately
preceding service snapshot.

The test ran as uid 1000 in a temporary bubblewrap namespace. The network
namespace differed from the host, only loopback was visible, effective
capabilities were zero, and NoNewPrivs was 1. Production paths, service sockets
and the NVMe device were absent. The root and /usr were read-only and /tmp
was a 64 MiB tmpfs. The launcher applied a 180-second wall limit, per-process
CPU and address-space limits, and a process limit shared with the host uid.
The sandbox exited after the run. No host configuration or worker was changed.

The transferred archive SHA-256 was
85dfcd6b34b54cfc7e20598042a47380c05d6e7829dfa936d6d94caf16bc9353.
Seven shell fixtures passed, covering self-healing preflight, build resume,
detached preparation, privilege wrapping, worker startup, lock budgets and
the preparation gate. All 28 portable-builder Python tests passed. The first
attempt stopped at the gate fixture because the sandbox lacked the awk
alternative. Adding its read-only executable symlink to the temporary
sandbox allowed the complete rerun to pass.

This establishes ARM64 userland behavior for the tested fixtures. Real
systemd worker lifecycle, Actions cancellation, production contention and
physical storage pressure were unverified by this synthetic smoke.

## Deployment and live build, 2026-12-24

Commit 71170665837de2d36ec0acb319ba33c3fdd176d2 was published to main
and installed on the ARM64 worker. The recipe was staged and the root-owned
helpers and trusted snapshot refreshed through the host update procedure.
HOST_TRUSTED_RECIPE, BUILD_HOST_PREFLIGHT and RUNNER_CHECK all passed.

[Actions run 51591396660](https://github.com/johnd0e/pib-image-builder/actions/runs/51591396660)
completed successfully for v0.7.24, pib5edu. Validation took 27 seconds,
preparation 7 minutes 9 seconds, and build and LAN publication 21 minutes
1 second. The immutable run ID was 20261224T130819Z-v0.7.24-389513.
Image preflight and the locked matrix passed. The current and run-specific
LAN catalogs and the image URL returned HTTP 200 from the worker. The image
response was sampled without downloading the full file. GitHub Release
publication was disabled.

The live run exercised normal preparation and build lifecycle. Contention,
cancellation and failure recovery under systemd remain unverified. Manual
verification in the Raspberry Pi Imager UI remains pending.
