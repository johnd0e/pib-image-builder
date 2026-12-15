#!/usr/bin/env bash
set -Eeuo pipefail
[[ $# == 3 && $1 =~ ^[0-9]+$ && $2 =~ ^v[0-9]+\.[0-9]+\.[0-9]+([.-][A-Za-z0-9.-]+)?$ ]] || exit 2
id=$1 version=$2 variant=$3
case "$variant" in all|pib4advanced|pib4edu|pib5advanced|pib5edu|pib5museum) ;; *) exit 2 ;; esac
directory=/home/pib/e2-stage/ci-prepare
log="$directory/$id.log"
status="$directory/$id.exit"
unit="pib-e2-prepare-gh-$id.service"
if [[ ! -s "$status" ]] && ! systemctl is-active --quiet "$unit"; then
  bash "$(dirname -- "$0")/prepare-run.sh" stage
fi
runner=/usr/local/sbin/pib-e2-ci-runner-privileged
sudo -n "$runner" prepare-start "$id" "$version" "$variant"
lines=0
while :; do
  if [[ -f "$log" ]]; then
    tail -n "+$((lines+1))" "$log"
    lines=$(wc -l <"$log")
  fi
  if [[ -s "$status" ]]; then
    read -r rc <"$status"
    [[ "$rc" =~ ^[0-9]+$ && "$rc" == 0 ]] || { echo "Preparation failed: $rc" >&2; exit 1; }
    exit 0
  fi
  if ! systemctl is-active --quiet "$unit"; then
    [[ -s "$status" ]] && continue
    echo "Preparation worker disappeared: $unit" >&2
    exit 1
  fi
  sleep 15
done
