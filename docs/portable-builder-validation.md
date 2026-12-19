# Portable builder validation

## Automated checks

The working tree was checked against base commit
`74334569d463f8150a1458428af376c3f42b0242`. Changes remained uncommitted.

On ARM64 Debian trixie:

- `python3 tests/test-portable-builder.py` passed 27 tests covering host
  settings, cache integrity, concurrency, pruning and prepared-run reuse.
- `python3 tests/test-ghcr-recovery.py recipe/pib-e2-fetch-ghcr-image.py`
  passed 3 tests.
- `python3 tests/test-ghcr-docker-load.py` passed with a real Docker daemon.
  The test removed its uniquely tagged image.
- All `tests/test-e2-*.sh` and `bash tests/test-workflow-dispatch.sh` passed.
- `bash tests/test-portable-account-container.sh ghcr.io/pib-rocks/pib-backend-flask-app:v0.7.22`
  passed with a non-default account and paths in a network-isolated container.
  Only block-device identity was stubbed.
- The robot-model fixture was subsequently extended to cover native and legacy
  pins and rerun successfully on ARM64.
- `git diff --check` passed. Bash syntax, LF and Python compilation checks
  also passed during local validation.

## Disposable host acceptance

A disposable Debian trixie ARM64 VM was provisioned with the `imagebuilder`
account and a distinct root device. Bootstrap, storage checks, host inspection,
Docker access, sudoers validation and the Imager HTTP health check passed.
The image's `/home/pib` identity was retained. The VM uses a dedicated cache.
The first image build exposed a missing PIMOD dependency. Bootstrap now installs
`units` and `fdisk`, and the host check verifies `units` and `sfdisk`. The
27-test suite and updated host check passed after this correction.
Physical boot acceptance remains a separate operator-authorized test.

## Release v0.7.23

The cold preparation downloaded the real ARM64 OCI blobs, model assets and
Raspberry Pi OS image. The first build stopped at the missing `units` command.
After installing it and correcting bootstrap, a fork of those prepared inputs
built successfully. The warm build also passed image preflight and compression.

The official OS catalog changed between attempts. The first warm attempt selected
a newer OS image and timed out downloading it. The successful comparison used the
cold run's saved official catalog as a test-only fixture. All pinned source,
base OS, OCI manifest, asset and recipe identities matched.

- Cold preparation: 191 OCI misses, 44 OCI hits, 22 object misses and one base
  OS miss. Logged transfers totaled 4,804,448,147 bytes.
- Warm preparation: 235 OCI hits, 22 object hits and one base OS hit.
  Logged cache transfers totaled zero bytes. Registry metadata and package
  manager traffic are outside this figure.
- Cold build `20261218T093900Z-v0.7.23-10373` and warm build
  `20261218T104723Z-v0.7.23-30896` passed the locked matrix and preflight.

After clearing the isolated shared cache, both original run statuses still
passed and their locks were free. An offline fork of the cold run validated
with identical input identities and an unchanged original lock. Fork
`20261219T123027Z-v0.7.23-50072` passed without downloading assets.

Both compressed image and manifest checksums were verified:

| Build | Image SHA-256 |
| --- | --- |
| Cold | `bf58d5a077128944efc2841693fc6326b958c916077bc2bedd11dad32aa692b8` |
| Warm | `51e4e3c667d385fda98615758f290d35b88397043b0ff92e005608c675f35890` |

See [disposable host acceptance](portable-builder-acceptance.md) for the procedure.
No production runner registration or published image was changed.
