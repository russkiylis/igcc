#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Compare private pre-BOLT frontends from one build. Neither is installed.
set -euo pipefail
umask 077
repo=$(cd "$(dirname "$0")/../.." && pwd)
out=$(realpath -e "$1")
archive=$(realpath -e "$2")
target=$3
rounds=${4:-4}
variant=${5:-pivot}
case "$variant" in pivot|filter|fold4|foldstore|locindex|locorder|optbytes|default|fused|ixreuse|token8|token32) ;; *) echo 'Unknown variant' >&2; exit 2;; esac
test ! -e "$target"
tmp=$(mktemp -d)
trap 'rm -f -- "$tmp/control" "$tmp/$variant" && rmdir -- "$tmp"' EXIT
for name in control "$variant"
do
  test -x "$out/$name/cc1plus"
  printf '%s\n' '#!/bin/bash' >"$tmp/$name"
  printf 'export COMPILER_PATH=%q\n' "$out/$name" >>"$tmp/$name"
  printf '%s\n' 'exec /usr/bin/g++ "$@"' >>"$tmp/$name"
  chmod 0700 "$tmp/$name"
  test "$("$tmp/$name" -print-prog-name=cc1plus)" -ef "$out/$name/cc1plus"
done
python3 -B -u "$repo/bench/github/quick.py" run "$archive" "$target" \
  --base "$tmp/control" --candidate "$tmp/$variant" --rounds "$rounds"
