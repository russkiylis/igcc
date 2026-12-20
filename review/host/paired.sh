#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Run after building the compilers. The caller creates reports/ and links upstream/.
set -euo pipefail
umask 077
export LC_ALL=C PATH=/usr/bin:/bin
unset GCC_EXEC_PREFIX LIBRARY_PATH COMPILER_PATH
src=$(realpath -e "$1")
archive=$(realpath -e "$2")
base=$(realpath -e "$3")
other=$(realpath -e "$4")
candidate=$5
[[ $candidate =~ ^[a-z][a-z0-9_-]*$ && $candidate != portable ]]
lab=$(pwd -P)
mkdir frontends drivers
for variant in portable "$candidate"
do
    if [[ $variant = portable ]]; then dir=$base; else dir=$other; fi
    (cd "$dir" && sha256sum cc1 cc1plus) > "reports/$variant.sha256"
    mkdir "frontends/$variant"
    for exe in cc1 cc1plus
    do
        ln -s "$dir/$exe" "frontends/$variant/$exe"
    done
    driver="drivers/$variant"
    printf '%s\n' '#!/bin/bash' >"$driver"
    printf 'export COMPILER_PATH=%q\n' "$lab/frontends/$variant" >>"$driver"
    printf '%s\n' 'exec /usr/bin/g++ "$@"' >>"$driver"
    chmod 0700 "$driver"
    test "$("$driver" -print-prog-name=cc1plus)" -ef "$dir/cc1plus"
    "$driver" -dM -E -x c++ /dev/null | sort > "$variant.macros"
    "$driver" -Q --help=target -c -x c++ /dev/null -o /dev/null > "$variant.target"
done
cmp portable.macros "$candidate.macros"
cmp portable.target "$candidate.target"
sha256sum *.macros *.target >reports/target.sha256
echo "$(date -u +%T) qt"
python3 -B -u "$src/bench/github/quick.py" run "$archive" reports/qt.json \
    --base drivers/portable --candidate "drivers/$candidate" --rounds 4
echo "$(date -u +%T) paired"
python3 -B -u "$src/review/gc/measure.py" . reports/speed.json \
    --variants portable "$candidate" --case ninja --case fmt --case eigen --case channel \
    --mode syntax --mode debug --rounds 6
