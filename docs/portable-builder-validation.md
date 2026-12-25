# Portable builder validation

## Automated checks

[Repository CI](../.github/workflows/repository-ci.yml) runs on pushes to main
and pull requests. It uses GitHub-hosted Linux and a disposable Debian container
for the account fixture. The release workflow and live VM tests remain separate.

Run the following checks on an ARM64 Debian or Raspberry Pi OS trixie builder.
The Docker load check requires a usable local daemon and removes its uniquely
tagged fixture image. For the portable account fixture, use a compatible
local ARM64 Debian image with Bash, Python 3, account-management utilities
and no existing `pib` account.

```bash
python3 tests/test-boot-test.py
python3 tests/test-boot-observer.py
python3 KVM/test-kvm-build.py
python3 tests/test-portable-builder.py
python3 tests/test-stream-hash.py
python3 tests/test-cow-variant.py
python3 tests/test-ghcr-recovery.py recipe/pib-fetch-ghcr-image.py
python3 tests/test-ghcr-docker-load.py
for check in tests/test-*.sh; do
  case "$check" in
    tests/test-portable-account-container.sh|tests/test-workflow-dispatch.sh) continue ;;
  esac
  bash "$check" || exit
done
bash tests/test-workflow-dispatch.sh
bash tests/test-portable-account-container.sh "<local-arm64-debian-image-ref>"
```

Record the checkout revision, commands and outcomes. Check Bash syntax and
line endings, compile changed Python files, and run `git diff --check`.

## Disposable host and image acceptance

Follow the [disposable host acceptance procedure](portable-builder-acceptance.md)
to check bootstrap, host prerequisites, cache behavior, reproducible inputs
and image preflight. Compare cold and warm runs with the same pinned inputs.
Cache transfer counters cover shared-cache downloads. Other traffic, such as
registry metadata and package downloads, can still occur.

The automated checks and image preflight cover builder behavior and offline
image prerequisites. Verify physical boot and device readiness separately on
authorized hardware. Use the [first-boot guide](first-boot.md) for status and
recovery checks, and record the precise image, variant, boot results and any
intervention.

## GHCR Docker load acceptance, 2026-12-24

The isolated ARM64 test ran `python3 tests/test-ghcr-docker-load.py` against
two temporary Docker daemons with separate data, execution and socket paths.
The fixture simulates registry responses and creates a small OCI image.
It checks load, inspect and the saved config digest. It does not test live
GHCR connectivity or import a full production image.

| Docker storage | Result |
| --- | --- |
| overlay2, containerd snapshotter disabled | FAIL: archive does not contain manifest.json |
| containerd snapshotter enabled (overlayfs) | PASS: GHCR_DOCKER_LOAD=PASS |

The temporary daemons had no bridge or iptables configuration. Their
directories were removed after the test. The worker's original Docker daemon
still reported overlayfs afterwards. No production Docker configuration changed.

The builder compatibility experiment is closed for the tested fixture.
Classic overlay2 rejected the helper's OCI layout without manifest.json.
The containerd image store passed load, platform inspection and saved config
digest verification. First boot uses a separate docker-save archive, so its
overlay2 recovery checks remain separate. Live GHCR access, full-size import
and hosted CI were outside this experiment.

## GHCR Docker load and corruption fixtures, 2026-12-25

The isolated x86-64 WSL daemon ran Docker 29.1.3 with the containerd
overlayfs image store. Default loading accepted a corrupt foreign ARM64
fixture without emitting an unpack error. Requesting the ARM64 platform
explicitly rejected both corrupt cases and allowed a verified retry in that
daemon. The flag's compatibility needs separate review before any
production change. [Docker load CLI](https://docs.docker.com/reference/cli/docker/image/load/)

The automated test verifies clean ARM64 load, inspect and saved config
identity. It uses the daemon's native architecture for the corruption
cases so Docker unpacks the layers and exercises its diagnostic path.
The native corruption fixture checks that the helper rejects same-size
corruption, preserves the selected tag, invalidates a corrupt shared hit
and recovers that object by a verified download. The production helper
continues to select ARM64 and use Docker diagnostics for shared hits.
An optional in-stream descriptor check is a separate proposal if coverage
beyond the supported native builder becomes necessary.

## Cache eviction acceptance

A private 160 MiB ext4 fixture recovered 25,168,896 bytes against a 22 MiB target, skipping a locked object and preserving recent objects. An unshared 64 MiB payload released approximately its size; a retained hard link kept its data blocks. Thirteen Linux cache tests passed. Fresh and locked partials survived, stale ordinary and image partials were removed, and the rendered prune hook worked with a private cache. The hook test had free space above target and did not run a full preparation. These checks do not establish Actions cancellation behavior.
