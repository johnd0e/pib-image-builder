#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  cat <<'EOF'
Usage: register-runner.sh --url URL --name NAME [--labels LABELS] [--group GROUP] [--work DIR] [--directory PATH]

Registers an additional self-hosted Linux runner without changing other installations.
The short-lived registration token is entered only at the interactive config.sh prompt.
EOF
}
die() { printf 'Runner registration failed: %s\n' "$*" >&2; exit 1; }

repo_url=''
runner_name=''
labels='pib-e2-image-builder'
runner_group='Default'
work_dir='_work'
install_dir=''
while (($#)); do
  case "$1" in
    --url) (($# >= 2)) || { usage >&2; exit 2; }; repo_url=$2; shift 2 ;;
    --name) (($# >= 2)) || { usage >&2; exit 2; }; runner_name=$2; shift 2 ;;
    --labels) (($# >= 2)) || { usage >&2; exit 2; }; labels=$2; shift 2 ;;
    --group) (($# >= 2)) || { usage >&2; exit 2; }; runner_group=$2; shift 2 ;;
    --work) (($# >= 2)) || { usage >&2; exit 2; }; work_dir=$2; shift 2 ;;
    --directory) (($# >= 2)) || { usage >&2; exit 2; }; install_dir=$2; shift 2 ;;
    --help|-h) usage; exit 0 ;;
    *) usage >&2; die "unknown argument: $1" ;;
  esac
done

[[ "$EUID" -ne 0 ]] || die 'run as the non-root account that will own the service'
[[ -n "$repo_url" && -n "$runner_name" ]] || { usage >&2; exit 2; }
[[ "$runner_name" =~ ^[A-Za-z0-9._-]+$ ]] || die 'runner name contains unsupported characters'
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

for tool in curl python3 tar sha256sum sudo awk; do command -v "$tool" >/dev/null || die "$tool is required"; done
install_dir="${install_dir:-$HOME/actions-runner-$runner_name}"
install_dir="$(mkdir -p "$(dirname -- "$install_dir")" && cd "$(dirname -- "$install_dir")" && printf '%s/%s\n' "$PWD" "$(basename -- "$install_dir")")"
[[ ! -e "$install_dir" ]] || die "target directory already exists; refusing to alter it: $install_dir"

printf 'Runner host: %s (%s)\nTarget repo: %s\nRunner name: %s\nLabels: %s\nInstall path: %s\n' \
  "$(hostname)" "$(uname -m)" "$repo_url" "$runner_name" "$labels" "$install_dir"
read -r -p 'Type REGISTER to create this additional runner: ' confirmation
[[ "$confirmation" == REGISTER ]] || die 'operator did not confirm'

case "$(uname -m)" in
  x86_64|amd64) arch='x64' ;;
  aarch64|arm64) arch='arm64' ;;
  *) die "unsupported Linux architecture: $(uname -m)" ;;
esac
release_json="$(mktemp)"
archive_tmp=''
cleanup() { rm -f -- "$release_json"; [[ -z "$archive_tmp" ]] || rm -f -- "$archive_tmp"; }
trap cleanup EXIT
curl --fail --silent --show-error --location https://api.github.com/repos/actions/runner/releases/latest -o "$release_json"
readarray -t runner_asset < <(python3 - "$release_json" "$arch" <<'PY'
import json, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
version = d.get("tag_name", "").removeprefix("v")
name = f"actions-runner-linux-{sys.argv[2]}-{version}.tar.gz"
asset = next((a for a in d.get("assets", []) if a.get("name") == name), None)
if not asset or not asset.get("browser_download_url"):
    raise SystemExit(f"official runner asset is missing: {name}")
digest = asset.get("digest", "")
if not digest.startswith("sha256:") or len(digest) != 71:
    raise SystemExit(f"GitHub did not publish a SHA-256 digest for {name}; refusing unverified download")
print(name)
print(asset["browser_download_url"])
print(digest.split(":", 1)[1])
PY
)
[[ ${#runner_asset[@]} -eq 3 ]] || die 'could not resolve a checksum-verified official runner package'
archive_name=${runner_asset[0]}
archive_url=${runner_asset[1]}
expected_sha=${runner_asset[2]}
install -d -m 0755 "$install_dir"
archive_tmp="$install_dir/$archive_name"
curl --fail --show-error --location --retry 3 "$archive_url" -o "$archive_tmp"
actual_sha="$(sha256sum "$archive_tmp" | awk '{print $1}')"
[[ "$actual_sha" == "$expected_sha" ]] || die "runner archive SHA-256 mismatch: expected $expected_sha, got $actual_sha"
tar -xzf "$archive_tmp" -C "$install_dir"
rm -f -- "$archive_tmp"
archive_tmp=''
[[ -x "$install_dir/config.sh" && -x "$install_dir/run.sh" ]] || die 'official runner extraction is incomplete'

cd -- "$install_dir"
printf 'Starting interactive GitHub runner registration. Enter the short-lived token only at the prompt.\n'
./config.sh --url "$repo_url" --name "$runner_name" --runnergroup "$runner_group" --work "$work_dir" --labels "$labels"
[[ -f .runner && -f .credentials && -x ./svc.sh ]] || die 'runner configuration did not create its expected local state'
sudo ./svc.sh install "$USER"
if ! sudo ./svc.sh start; then
  sudo ./svc.sh status || true
  unit="$(python3 -c 'import json; d=json.load(open(".service", encoding="utf-8-sig")); print(d.get("serviceName", "unknown"))')"
  sudo journalctl -u "$unit" -n 60 --no-pager || true
  die 'systemd service failed to start; inspect its status before retrying'
fi
sudo ./svc.sh status
printf 'ACTIONS_RUNNER_REGISTERED=PASS name=%s directory=%s\n' "$runner_name" "$install_dir"
