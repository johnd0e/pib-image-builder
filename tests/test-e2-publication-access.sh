#!/usr/bin/env bash
set -Eeuo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
python3 - "$root" <<'PYTEST'
from pathlib import Path
import sys
root = Path(sys.argv[1])
wrapper = (root / "recipe/pib-e2-ci-runner-privileged").read_text()
build = (root / "recipe/pib-build-e2-locked-variants").read_text()
embedded = wrapper.split("<<'PYACCESS'\n", 1)[1].split("\nPYACCESS", 1)[0]
compile(embedded, "publication-access", "exec")
assert 'repair-publication)' in wrapper
assert embedded.index('digest.hexdigest()') < embedded.index('os.fchown(fd, 0, gid)')
assert 'os.O_NOFOLLOW' in embedded and 'st.st_nlink == 1' in embedded
assert 'chgrp pib -- "$candidate_root" "$image"' in build
assert 'chmod 0750 -- "$candidate_root"' in build
assert 'chmod 0640 -- "$image"' in build
PYTEST
echo 'Publication access checks passed.'
