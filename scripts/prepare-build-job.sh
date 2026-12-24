#!/usr/bin/env bash
set -Eeuo pipefail
[[ $# == 3 && $1 =~ ^[0-9]+$ && $2 =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || exit 2
id=$1 version=$2 variant=$3
min_free_gib="${PIB_IMAGE_MIN_FREE_GIB:-100}"
[[ "$min_free_gib" =~ ^[1-9][0-9]{0,2}$ ]] && ((min_free_gib <= 100)) || { echo 'Invalid minimum free GiB.' >&2; exit 2; }
script_dir="$(cd -- "$(dirname -- "$0")" && pwd -P)"
if [[ "$variant" != all ]]; then
  bash "$script_dir/../recipe/pib-select-variants" --variant "$variant" >/dev/null
fi
deadline="${PIB_IMAGE_JOB_DEADLINE_EPOCH:-$(( $(date +%s) + 21600 ))}"
[[ "$deadline" =~ ^[1-9][0-9]{0,10}$ ]] || { echo 'Invalid preparation deadline.' >&2; exit 2; }
stage_root="${PIB_IMAGE_STAGE_ROOT:-$(python3 "$script_dir/host-settings.py" get stage_root)}"
directory="$stage_root/ci-prepare"
log="$directory/$id.log"
status="$directory/$id.exit"
unit="pib-prepare-gh-$id.service"
if [[ ! -s "$status" ]] && ! systemctl is-active --quiet "$unit"; then
  (( deadline > $(date +%s) )) || { echo PIB_IMAGE_DEADLINE_EXPIRED >&2; exit 75; }
fi
mkdir -p "$directory"
policy="$directory/$id.min-free-gib"
if [[ ! -e "$policy" && ! -s "$status" ]] && ! systemctl is-active --quiet "$unit"; then
  (set -o noclobber; printf '%s\n' "$min_free_gib" >"$policy")
fi
if [[ ! -s "$status" ]] && ! systemctl is-active --quiet "$unit"; then
  stage_output="$(bash "$(dirname -- "$0")/prepare-run.sh" stage)"
  printf '%s\n' "$stage_output"
  mapfile -t digests < <(sed -n 's/^PIB_IMAGE_RECIPE_STAGE_SHA256=//p' <<<"$stage_output")
  [[ "${#digests[@]}" == 1 && "${digests[0]}" =~ ^[0-9a-f]{64}$ ]] || { echo 'Missing staged recipe digest.' >&2; exit 1; }
  recipe_digest="${digests[0]}"
fi
runner=/usr/local/sbin/pib-build-control
sudo -n "$runner" prepare-start "$id" "$version" "$variant" "$deadline" "${recipe_digest:-}"
lines=0
while :; do
  if [[ -f "$log" ]]; then
    # The final result is read from the atomic result file below.
    tail -n "+$((lines+1))" "$log" | sed '/^PIB_IMAGE_INPUT_PREPARATION_PASS /d'
    lines=$(wc -l <"$log")
  fi
  if [[ -s "$status" ]]; then
    read -r rc <"$status"
    [[ "$rc" =~ ^[0-9]+$ && "$rc" == 0 ]] || { echo "Preparation failed: $rc" >&2; exit 1; }
    result="$directory/$id.result"
    [[ -s "$result" ]] || { echo 'Preparation result record is missing.' >&2; exit 1; }
    run_id=$(sed -n 's/^run_id=//p' "$result")
    grep -Fxq "version=$version" "$result" && grep -Fxq "variant=$variant" "$result" \
      && [[ "$run_id" =~ ^[0-9]{8}T[0-9]{6}Z-v[0-9]+\.[0-9]+\.[0-9]+-[0-9]+$ ]] \
      || { echo 'Preparation result does not match the request.' >&2; exit 1; }
    echo "PIB_IMAGE_INPUT_PREPARATION_PASS run_id=$run_id"
    exit 0
  fi
  if ! systemctl is-active --quiet "$unit"; then
    [[ -s "$status" ]] && continue
    echo "Preparation worker disappeared: $unit" >&2
    exit 1
  fi
  sleep 15
done
