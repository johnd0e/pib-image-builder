#!/usr/bin/env bash
set -euo pipefail

finalize=recipe/pib-e2-finalize
preflight=recipe/pib-e2-image-preflight
grep -Fq 'chmod 0644 /home/pib/Desktop/Cerebra.desktop' "$finalize"
grep -Fqx 'Exec=/usr/local/bin/pib-cerebra %u' "$finalize"
grep -Fqx 'MimeType=x-scheme-handler/pib-cerebra;' "$finalize"
grep -Fq 'x-scheme-handler/pib-cerebra=pib-cerebra.desktop' "$preflight"
grep -Fq 'ln -sfn /usr/local/lib/pib-e2/pib-cerebra-launcher.sh /usr/local/bin/pib-cerebra' "$finalize"
grep -Fq 'readlink "$uri_target"' "$preflight"
grep -Fq 'Type=Link' "$preflight"
grep -Fq 'URL=pib-cerebra://open' "$preflight"
grep -Fqx 'Exec=/usr/local/bin/pib-e2-open-hardware-ids' "$finalize"
grep -Fq 'pib-cerebra://hardware-ids) url=http://127.0.0.1/system/hardware-ids' "$finalize"
grep -Fq 'INSTALL 755 @@RECIPE_DIR@@/pib-e2-open-hardware-ids' recipe/pib-blockly-e2-locked.Pifile
shortcut_tmp=$(mktemp -d)
trap 'rm -rf -- "$shortcut_tmp"' EXIT
sed -n "/^cat >\/home\/pib\/Desktop\/Cerebra.desktop <<'DESKTOP'/,/^DESKTOP$/p" "$finalize" |
  sed '1d;$d' >"$shortcut_tmp/Cerebra.desktop"
grep -Fxq 'Type=Link' "$shortcut_tmp/Cerebra.desktop"
grep -Fxq 'URL=pib-cerebra://open' "$shortcut_tmp/Cerebra.desktop"
if grep -q '^Exec=' "$shortcut_tmp/Cerebra.desktop"; then exit 1; fi
sed -n "/<<'CEREBRA_URI_LAUNCHER'/,/^CEREBRA_URI_LAUNCHER$/p" "$finalize" |
  sed '1d;$d' >"$shortcut_tmp/uri-launcher.sh"
bash -n "$shortcut_tmp/uri-launcher.sh"
# The copied launcher is pinned to the tested upstream implementation.
[[ "$(sha256sum "$shortcut_tmp/uri-launcher.sh" | cut -d' ' -f1)" == 675ec38b059aefdf21772750ffc8f131718371b318da5044a137aa25fac37c88 ]]
# Exercise selection against old, complete, partial and malformed backend sources.
sed -n '/^select_cerebra_launcher() {/,/^}/p' "$finalize" >"$shortcut_tmp/select.sh"
source "$shortcut_tmp/select.sh"
fake_backend="$shortcut_tmp/backend"
mkdir -p "$fake_backend/setup"
[[ "$(select_cerebra_launcher "$fake_backend")" == fallback ]]
printf '%s\n' '#!/bin/bash' 'exit 0' >"$fake_backend/setup/pib-cerebra-launcher.sh"
printf '%s\n' 'function install_cerebra_desktop_shortcut() {' '  : ' '}' >"$fake_backend/setup/setup-pib.sh"
[[ "$(select_cerebra_launcher "$fake_backend")" == fallback ]]
printf '%s\n' 'run_step "Install Cerebra desktop shortcut" install_cerebra_desktop_shortcut || true' >>"$fake_backend/setup/setup-pib.sh"
[[ "$(select_cerebra_launcher "$fake_backend")" == "$fake_backend/setup/pib-cerebra-launcher.sh" ]]
printf '%s\n' 'if then' >"$fake_backend/setup/pib-cerebra-launcher.sh"
if select_cerebra_launcher "$fake_backend" 2>/dev/null; then
  echo 'A malformed upstream launcher must fail selection.' >&2
  exit 1
fi

# Exercise the exact MIME registration code used by the image finalizer.
temporary=$(mktemp -d)
trap 'rm -rf -- "$temporary" "$shortcut_tmp"' EXIT
sed -n "/<<'PY_MIME'/,/^PY_MIME$/p" "$finalize" | sed '1d;$d' >"$temporary/register.py"
printf '%s\n' '[Default Applications]' 'text/plain=editor.desktop' \
  'x-scheme-handler/pib-cerebra=old.desktop' '[Added Associations]' 'text/plain=editor.desktop' >"$temporary/mimeapps.list"
python3 "$temporary/register.py" "$temporary/mimeapps.list"
cp "$temporary/mimeapps.list" "$temporary/first"
python3 "$temporary/register.py" "$temporary/mimeapps.list"
cmp "$temporary/first" "$temporary/mimeapps.list"
grep -qx 'text/plain=editor.desktop' "$temporary/mimeapps.list"
grep -qx 'x-scheme-handler/pib-cerebra=pib-cerebra.desktop' "$temporary/mimeapps.list"
python3 "$temporary/register.py" "$temporary/new.list"
grep -qx 'x-scheme-handler/pib-cerebra=pib-cerebra.desktop' "$temporary/new.list"
echo 'Cerebra app shortcut checks passed.'

# Exercise the generated launcher with a fake browser and local readiness probe.
sed -n "/<<'LAUNCHER'/,/^LAUNCHER$/p" "$finalize" | sed '1d;$d' >"$temporary/launcher.sh"
cat >"$temporary/curl" <<'STUB'
#!/bin/sh
exit 0
STUB
cat >"$temporary/chromium" <<'STUB'
#!/bin/sh
[ "${BROWSER_FAIL:-0}" != 1 ] || exit 1
printf '%s\n' "$@" >"$LAUNCH_LOG"
STUB
chmod +x "$temporary/curl" "$temporary/chromium"
sed -i "s|/usr/bin/curl|$temporary/curl|g; s|/usr/bin/chromium|$temporary/chromium|g" "$temporary/launcher.sh"
HOME="$temporary/home" LAUNCH_LOG="$temporary/browser-args" bash "$temporary/launcher.sh" pib-cerebra://hardware-ids
grep -Fqx -- '--start-maximized' "$temporary/browser-args"
grep -Fqx -- '--app=http://127.0.0.1/system/hardware-ids' "$temporary/browser-args"
mkdir -p "$temporary/confirm-bin"
cat >"$temporary/confirm-bin/python3" <<'STUB'
#!/bin/sh
# The real DevTools response is tested by test-firstboot-resilience.py.
cat >/dev/null
[ "${BROWSER_FAIL:-0}" != 1 ]
STUB
printf '#!/bin/sh\nexit 0\n' >"$temporary/confirm-bin/logger"
chmod +x "$temporary/confirm-bin/python3" "$temporary/confirm-bin/logger"
PATH="$temporary/confirm-bin:$PATH" HOME="$temporary/home" LAUNCH_LOG="$temporary/browser-args" bash "$temporary/launcher.sh" pib-cerebra://hardware-ids --confirm-start
grep -Fqx -- '--start-maximized' "$temporary/browser-args"
if PATH="$temporary/confirm-bin:$PATH" HOME="$temporary/home" LAUNCH_LOG="$temporary/browser-args" BROWSER_FAIL=1 bash "$temporary/launcher.sh" pib-cerebra://hardware-ids --confirm-start; then
  echo 'A failed browser launch must be reported.' >&2
  exit 1
fi
if HOME="$temporary/home" LAUNCH_LOG="$temporary/browser-args" bash "$temporary/launcher.sh" unknown; then
  echo 'Unknown Cerebra routes must be rejected.' >&2
  exit 1
fi

# Exercise waiting, once-only launch, and retry after a failed launch.
mkdir -p "$temporary/home/.local/bin" "$temporary/bin"
sed "s|/var/lib/pib-e2-image/firstboot-complete|$temporary/complete|g" \
  recipe/pib-e2-open-hardware-ids >"$temporary/open.sh"
cat >"$temporary/bin/flock" <<'STUB'
#!/bin/sh
# Git Bash lacks flock. This fixture exercises launch flow without concurrency.
exit 0
STUB
cat >"$temporary/bin/sleep" <<'STUB'
#!/bin/sh
[ "${FAIL_LAUNCH:-0}" != 1 ] || exit 1
printf 'ready\n' >"$TEST_COMPLETE"
STUB
cat >"$temporary/home/.local/bin/pib-cerebra-launch" <<'STUB'
#!/bin/sh
printf '%s %s\n' "$1" "$2" >>"$LAUNCH_LOG"
[ "$FAIL_LAUNCH" != 1 ]
STUB
chmod +x "$temporary/bin/flock" "$temporary/bin/sleep" "$temporary/home/.local/bin/pib-cerebra-launch"
export HOME="$temporary/home" PATH="$temporary/bin:$PATH" TEST_COMPLETE="$temporary/complete"
export LAUNCH_LOG="$temporary/launches" FAIL_LAUNCH=0
bash "$temporary/open.sh"
bash "$temporary/open.sh"
[[ "$(wc -l <"$LAUNCH_LOG")" -eq 1 ]]
grep -Fqx 'pib-cerebra://hardware-ids --confirm-start' "$LAUNCH_LOG"
rm -- "$HOME/.local/state/pib-e2/hardware-ids-opened"
export FAIL_LAUNCH=1
if bash "$temporary/open.sh"; then
  echo 'Failed launch must return an error.' >&2
  exit 1
fi
[[ ! -e "$HOME/.local/state/pib-e2/hardware-ids-opened" ]]
