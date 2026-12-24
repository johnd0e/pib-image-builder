#!/usr/bin/env bash
set -Eeuo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
mkdir "$tmp/bin"
sed -n '/# BEGIN HTTP ACTIVATION/,/# END HTTP ACTIVATION/p' \
  "$root/scripts/update-pib-host-helpers-install.sh" >"$tmp/function"
cat >"$tmp/bin/systemctl" <<'EOF'
#!/usr/bin/env bash
set -eu
action=$1
[[ "${FAIL_STEP:-}" != "$action" ]] || exit 1
case "$action" in
  daemon-reload) exit 0 ;;
  enable) echo enabled >"$STATE" ;;
  is-enabled) cat "$STATE" 2>/dev/null || echo disabled ;;
  *) exit 2 ;;
esac
EOF
chmod +x "$tmp/bin/systemctl"
cat >"$tmp/run" <<'EOF'
#!/usr/bin/env bash
set -Eeuo pipefail
die() { echo "$*" >&2; exit 1; }
install_checked_file() { install -m 0644 "$1" "$2"; }
source "$FIXTURE/function"
activate_http_unit "$FIXTURE/source" "$FIXTURE/unit" "$FIXTURE/pending"
EOF
export PATH="$tmp/bin:$PATH" FIXTURE="$tmp" STATE="$tmp/state"
echo unit >"$tmp/source"
for step in daemon-reload enable; do
  rm -f "$tmp/unit" "$tmp/pending" "$STATE"
  if FAIL_STEP="$step" bash "$tmp/run"; then echo "Expected $step failure" >&2; exit 1; fi
  [[ -f "$tmp/unit" && -f "$tmp/pending" ]]
  bash "$tmp/run"
  [[ ! -e "$tmp/pending" && "$(cat "$STATE")" == enabled ]]
done
echo disabled >"$STATE"
if bash "$tmp/run"; then echo 'Disabled existing unit was accepted' >&2; exit 1; fi
[[ "$(cat "$STATE")" == disabled && ! -e "$tmp/pending" ]]
echo HTTP_ACTIVATION_TEST=PASS
