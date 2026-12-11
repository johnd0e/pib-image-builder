#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  cat <<'EOF'
Usage: transfer-runner.sh --directory PATH --url URL --name NAME [--labels LABELS] [--group GROUP] [--work DIR]

Moves exactly one configured runner installation to another GitHub repository/name.
The helper removes the old registration, so a failed transfer can leave it offline.
Removal tokens are read without echo and passed to config.sh's documented
--token argument; registration tokens are entered at the config.sh prompt.
EOF
}
die() { printf 'Runner transfer failed: %s\n' "$*" >&2; exit 1; }

install_dir=''
repo_url=''
runner_name=''
labels='pib-e2-image-builder'
runner_group='Default'
work_dir='_work'
while (($#)); do
  case "$1" in
    --directory) (($# >= 2)) || { usage >&2; exit 2; }; install_dir=$2; shift 2 ;;
    --url) (($# >= 2)) || { usage >&2; exit 2; }; repo_url=$2; shift 2 ;;
    --name) (($# >= 2)) || { usage >&2; exit 2; }; runner_name=$2; shift 2 ;;
    --labels) (($# >= 2)) || { usage >&2; exit 2; }; labels=$2; shift 2 ;;
    --group) (($# >= 2)) || { usage >&2; exit 2; }; runner_group=$2; shift 2 ;;
    --work) (($# >= 2)) || { usage >&2; exit 2; }; work_dir=$2; shift 2 ;;
    --help|-h) usage; exit 0 ;;
    *) usage >&2; die "unknown argument: $1" ;;
  esac
done

[[ "$EUID" -ne 0 ]] || die 'run as the non-root account that owns this runner'
[[ -n "$install_dir" && -n "$repo_url" && -n "$runner_name" ]] || { usage >&2; exit 2; }
[[ "$runner_name" =~ ^[A-Za-z0-9._-]+$ ]] || die 'new runner name contains unsupported characters'
[[ "$labels" =~ ^[A-Za-z0-9._,-]+$ ]] || die 'labels must be comma-separated simple labels'
runner_group_re='^[A-Za-z0-9._ -]+$'
[[ "$runner_group" =~ $runner_group_re ]] || die 'runner group contains unsupported characters'
[[ "$work_dir" != */* && "$work_dir" != . && "$work_dir" != .. ]] || die 'work directory must be a name, not a path'
python3 - "$repo_url" <<'PY'
import sys
from urllib.parse import urlsplit
u = urlsplit(sys.argv[1])
if u.scheme != "https" or not u.netloc or u.query or u.fragment or u.path.rstrip("/").count("/") != 2:
    raise SystemExit("repository URL must be an HTTPS URL ending in /OWNER/REPOSITORY")
PY

install_dir="$(cd -- "$install_dir" 2>/dev/null && pwd -P)" || die 'runner directory does not exist'
[[ "$install_dir" != / && -x "$install_dir/config.sh" && -x "$install_dir/svc.sh" && -f "$install_dir/.runner" && -f "$install_dir/.credentials" ]] || die 'directory is not a complete configured runner installation'
command -v sudo >/dev/null || die 'sudo is required for service management'
old_identity="$(python3 - "$install_dir/.runner" <<'PY'
import json, sys
with open(sys.argv[1], encoding="utf-8-sig") as f:
    d=json.load(f)
name=d.get("agentName")
url=d.get("gitHubUrl") or d.get("serverUrl")
if not name or not url:
    raise SystemExit("runner identity is incomplete in .runner")
print(f"{name}\t{url}")
PY
)" || die 'could not read current runner identity'
old_name=${old_identity%%$'\t'*}
old_url=${old_identity#*$'\t'}
printf 'Existing runner: %s\nCurrent GitHub URL: %s\nDirectory: %s\nDestination URL: %s\nNew name: %s\nLabels: %s\n' \
  "$old_name" "$old_url" "$install_dir" "$repo_url" "$runner_name" "$labels"
read -r -p "This removes the existing registration. Type MOVE $old_name to continue: " confirmation
[[ "$confirmation" == "MOVE $old_name" ]] || die 'operator did not confirm exact existing runner name'

cd -- "$install_dir"
sudo ./svc.sh stop
sudo ./svc.sh uninstall
printf 'Removing the old registration. Enter its one-hour removal token when prompted below.\n'
read -r -s -p 'One-hour GitHub removal token (input hidden): ' remove_token
printf '\n'
[[ -n "$remove_token" ]] || die 'empty runner removal token'
# config.sh exposes no stdin/environment token interface; its documented
# --token parameter places this short-lived value in process arguments briefly.
./config.sh remove --token "$remove_token"
unset remove_token
printf 'Registering the new repository runner. Enter its short-lived registration token at config.sh prompt.\n'
./config.sh --url "$repo_url" --name "$runner_name" --runnergroup "$runner_group" --work "$work_dir" --labels "$labels"
[[ -f .runner && -f .credentials && -x ./svc.sh ]] || die 'new runner configuration did not create its expected state'
sudo ./svc.sh install "$USER"
if ! sudo ./svc.sh start; then
  sudo ./svc.sh status || true
  unit="$(python3 -c 'import json; d=json.load(open(".service", encoding="utf-8-sig")); print(d.get("serviceName", "unknown"))')"
  sudo journalctl -u "$unit" -n 60 --no-pager || true
  die 'new runner systemd service failed to start; inspect its status'
fi
sudo ./svc.sh status
new_name="$(python3 -c 'import json; print(json.load(open(".runner", encoding="utf-8-sig"))["agentName"])')"
[[ "$new_name" == "$runner_name" ]] || die "configured runner name is $new_name, expected $runner_name"
printf 'ACTIONS_RUNNER_TRANSFER=PASS old_name=%s new_name=%s new_url=%s directory=%s\n' "$old_name" "$runner_name" "$repo_url" "$install_dir"
