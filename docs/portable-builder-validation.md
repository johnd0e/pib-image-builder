# Portable builder validation

## Automated checks

Run the following checks on an ARM64 Debian or Raspberry Pi OS trixie builder.
The Docker load check requires a usable local daemon and removes its uniquely
tagged fixture image. For the portable account fixture, use a compatible
local ARM64 Debian image with Bash, Python 3, account-management utilities
and no existing `pib` account.

```bash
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
