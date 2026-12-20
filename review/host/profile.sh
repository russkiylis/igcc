#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Change only the BOLT layout of the existing portable C++ compiler.
set -euo pipefail
umask 077
export LC_ALL=C PATH=/usr/bin:/bin
unset GCC_EXEC_PREFIX LIBRARY_PATH COMPILER_PATH
here=$(dirname "$(realpath -e "$0")")
root=$(realpath -e "$1")
src=$(realpath -e "$2")
portable=$(realpath -e "$3")
archive=$(realpath -e "$4")
lab=$root/host-profile
[[ $(uname -m) = x86_64 && $(cat "$src/VERSION") = '0.4.1~exp3' ]]
mkdir "$lab"
cd "$lab"
mkdir instrument profiles final reports
ln -s "$root/upstream" upstream
cp "$here/training.cc" .
bolt=/usr/lib/llvm-19/bin/llvm-bolt
input=$portable/build/gcc/cc1plus
pkg-config --modversion Qt5Core >reports/qt-version
read -r -a flags <<<"$(pkg-config --cflags Qt5Core)"
(cd "$portable" && sha256sum build/gcc/cc1plus bolt/cc1plus.fdata bolt/final/cc1plus) >reports/input.sha256
sha256sum training.cc >reports/training.sha256
echo "$(date -u +%T) instrument"
"$bolt" "$input" -o instrument/cc1plus --thread-count=5 --instrument \
    --instrumentation-file="$lab/profiles/q.fdata" --instrumentation-file-append-pid \
    >instrument.log 2>&1
export COMPILER_PATH="$lab/instrument"
test "$(g++ -print-prog-name=cc1plus)" -ef instrument/cc1plus
echo "$(date -u +%T) train"
for level in -O0 -O2; do
    g++ -std=c++20 -fPIC -g "$level" "${flags[@]}" -c training.cc -o training.o
done
unset COMPILER_PATH
files=(profiles/q.fdata*)
[[ ${#files[@]} = 2 ]]
merge-fdata-19 "$portable/bolt/cc1plus.fdata" "${files[@]}" >combined.fdata
sha256sum combined.fdata >>reports/training.sha256
echo "$(date -u +%T) optimize"
"$bolt" "$input" -o final/cc1plus --thread-count=5 --data=combined.fdata \
    --reorder-blocks=ext-tsp --reorder-functions=cdsort --split-functions --split-all-cold \
    --dyno-stats >optimize.log 2>&1
ln -s "$portable/bolt/final/cc1" final/cc1
bash "$here/paired.sh" "$src" "$archive" "$portable/bolt/final" "$lab/final" profile
