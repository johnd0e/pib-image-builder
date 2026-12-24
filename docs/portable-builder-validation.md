# Portable builder validation

## Automated checks

Run the following checks on an ARM64 Debian or Raspberry Pi OS trixie builder.
The Docker load check requires a usable local daemon and removes its uniquely
tagged fixture image. For the portable account fixture, use a compatible
local ARM64 Debian image with Bash, Python 3, account-management utilities
and no existing `pib` account.

```bash
python3 tests/test-portable-builder.py
python3 tests/test-ghcr-recovery.py recipe/pib-e2-fetch-ghcr-image.py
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
