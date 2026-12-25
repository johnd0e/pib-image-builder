#!/usr/bin/env bash
set -Eeuo pipefail

[[ ( $# == 1 || $# == 2 ) && $1 =~ ^[0-9]+$ ]] || { echo 'Expected GitHub run ID' >&2; exit 2; }
[[ "$(id -un)" == pib && "$(uname -m)" == aarch64 ]] || { echo 'Expected ARM64 build account' >&2; exit 1; }
[[ "$(findmnt -nro SOURCE /)" == /dev/nvme0n1p2 ]] || { echo 'Unexpected root device' >&2; exit 1; }
cd -- "$(dirname -- "$0")/.."
version=v0.7.24
variants=pib5edu,pib4edu
export PIB_IMAGE_MIN_FREE_GIB=100
export PIB_IMAGE_JOB_DEADLINE_EPOCH=$(( $(date +%s) + 21000 ))
work="$(mktemp -d /var/tmp/pib-measure-XXXXXXXX)"
cleanup() {
  [[ "$work" =~ ^/var/tmp/pib-measure-[A-Za-z0-9]+$ ]] || return 1
  rm -rf -- "$work"
}
trap cleanup EXIT

measure() {
  local label=$1 start end rc
  shift
  start="$(date +%s%N)"
  echo "MEASURE_START phase=$label"
  if "$@"; then rc=0; else rc=$?; fi
  end="$(date +%s%N)"
  echo "MEASURE_END phase=$label elapsed_ns=$((end-start)) exit=$rc"
  return "$rc"
}

report_variants() {
  local phase=$1 run_id=$2
  python3 - "$phase" "$run_id" "$(python3 scripts/host-settings.py get data_root)" <<'PYTIMING'
import re, sys
from pathlib import Path
phase, run_id, data_root = sys.argv[1:]
lines = ((Path(data_root) / 'logs') / run_id / 'matrix.log').read_text().splitlines()
start = [int(re.search(r'time_ns=(\d+)', l)[1]) for l in lines if l.startswith('PIB_IMAGE_MATRIX_START ')]
ends = [(re.search(r'variant=(\w+)', l)[1], int(re.search(r'time_ns=(\d+)', l)[1])) for l in lines if l.startswith('PIB_IMAGE_VARIANT_COMPLETE ')]
if len(start) != 1 or [v for v, _ in ends] != ['pib5edu', 'pib4edu']:
    raise SystemExit('Missing or ambiguous variant timing markers')
previous = start[0]
for variant, end in ends:
    if end < previous:
        raise SystemExit('Invalid timing order')
    print(f'MEASURE_VARIANT phase={phase} variant={variant} elapsed_ns={end-previous}', flush=True)
    previous = end
print(f'MEASURE_MATRIX phase={phase} elapsed_ns={previous-start[0]}', flush=True)
PYTIMING
}

phases=(initial repeat)
if (( $# == 2 )); then
  [[ $2 =~ ^[0-9]{8}T[0-9]{6}Z-v0\.7\.24-[0-9]+$ ]] || exit 2
  grep -qx "result=PASS" "$(python3 scripts/host-settings.py get data_root)/logs/$2/matrix.status"
  grep -qx "run_id=$2" "$(python3 scripts/host-settings.py get data_root)/logs/$2/matrix.status"
  report_variants initial "$2"
  phases=(repeat)
fi

for phase in "${phases[@]}"; do
  bash scripts/check-build-host.sh
  # The privileged preparation service needs a unique numeric request ID.
  if [[ "$phase" == initial ]]; then request_id="${1}1"; else request_id="${1}2"; fi
  [[ ! -e "/home/pib/pib-image-stage/ci-prepare/$request_id.exit" ]] || { echo 'Request ID already exists' >&2; exit 1; }
  measure "$phase.prepare" bash scripts/prepare-build-job.sh "$request_id" "$version" "pib4edu,pib5edu" | tee "$work/$phase.prepare.log"
  mapfile -t ready < <(sed -n 's/^PIB_IMAGE_INPUT_PREPARATION_PASS run_id=//p' "$work/$phase.prepare.log")
  [[ ${#ready[@]} == 1 && "${ready[0]}" =~ ^[0-9]{8}T[0-9]{6}Z-v0\.7\.24-[0-9]+$ ]] || { echo 'Missing unique prepared run ID' >&2; exit 1; }
  run_id="${ready[0]}"
  echo "MEASURE_RUN phase=$phase run_id=$run_id"
  sudo -n /usr/local/sbin/pib-build-control verify-prepared "$run_id"
  remaining=$((PIB_IMAGE_JOB_DEADLINE_EPOCH - $(date +%s)))
  (( remaining > 60 && remaining <= 21600 )) || { echo 'Deadline expired' >&2; exit 75; }
  measure "$phase.build" bash scripts/build-image.sh "$run_id" "$variants" "$remaining"
  report_variants "$phase" "$run_id"
  echo "MEASURE_COMPLETE phase=$phase run_id=$run_id"
done
