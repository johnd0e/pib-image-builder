#!/bin/bash
set -euo pipefail

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../recipe" && pwd)"
selector="$script_dir/pib-e2-select-variants"
expected_all=$'pib4advanced\npib4edu\npib5advanced\npib5edu\npib5museum'
select_variants() { bash "$selector" "$@"; }

actual_all="$(select_variants --all)"
[[ "$actual_all" == "$expected_all" ]]
[[ "$(select_variants)" == $'pib4edu\npib5edu' ]]
[[ "$(select_variants --variant pib5edu)" == pib5edu ]]
[[ "$(select_variants --variant pib5edu,pib4edu)" == $'pib5edu\npib4edu' ]]
for invalid in '' ',pib4edu' 'pib4edu,' 'pib4edu,,pib5edu' 'pib4edu,pib4edu' 'pib4edu,unknown' 'pib4edu;echo' $'pib4edu\ninvalid'; do
  if select_variants --variant "$invalid" >/dev/null 2>&1; then
    echo "Invalid selection accepted: $invalid" >&2; exit 1
  fi
done

if select_variants --variant unknown >/dev/null 2>&1; then
  echo 'Unknown variant was accepted.' >&2
  exit 1
fi
if select_variants --variant >/dev/null 2>&1; then
  echo 'Missing variant value was accepted.' >&2
  exit 1
fi
if select_variants --all extra >/dev/null 2>&1; then
  echo 'Extra arguments were accepted.' >&2
  exit 1
fi

echo 'E2 variant selection checks passed.'
