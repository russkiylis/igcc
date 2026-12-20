#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Train an isolated host-only variant. No target flags change. No package is made.
set -euo pipefail
umask 077
export LC_ALL=C PATH=/usr/bin:/bin
here=$(dirname "$(realpath -e "$0")")
root=$(realpath -e "$1")
src=$(realpath -e "$2")
portable=$(realpath -e "$3")
archive=$(realpath -e "$4")
training=$(realpath -e "$5")
mode=$6
[[ $mode == v3 || $mode == train || $mode == full ]]
lab=$root/host-$mode
[[ $(uname -m) == x86_64 && ! -e "$lab" && ! -L "$lab" ]]
if [[ $mode == v3 ]]; then
    /lib64/ld-linux-x86-64.so.2 --help | grep -F 'x86-64-v3 (supported, searched)'
fi
[[ $(cat "$src/VERSION") == "0.4.1~exp3" ]]
echo "b25843d56f5930c7fbba892f75f6dc68e9fe0b64e5eaa9ef1426f6dad508615e  $src/tools/build-gcc" | sha256sum -c -
mkdir "$lab"
cd "$lab"
mkdir reports
ln -s "$root/upstream" upstream
cp -a "$src/tools" "$src/patches" .
export JOBS=10 THINLTO_JOBS=4 WORK="$lab/native" TRAIN_SRC="$lab/train-src" IGCC_HOST=clang
if [[ $mode == v3 ]]; then
    sed -i 's/-march=x86-64 -mtune=generic/-march=x86-64-v3 -mtune=generic/' tools/build-gcc
    grep -Fxq '        tune="-march=x86-64-v3 -mtune=generic"' tools/build-gcc
elif [[ $mode == full ]]; then
    # The regular LTO link may need much more RAM. Leave room for unrelated processes.
    ld.lld-19 --help | grep -F -- '--lto-partitions=<value>'
    sed -i -e 's/-flto=thin"/-flto=full"/' \
           -e 's/,--thinlto-jobs=\$thin_jobs"/,--lto-partitions=$thin_jobs"/' \
           -e '/ldflags+=.*,--thinlto-cache-dir=/d' tools/build-gcc
    grep -Fq -- '-flto=full"' tools/build-gcc
    grep -Fq -- ',--lto-partitions=$thin_jobs"' tools/build-gcc
else
    echo 'aed1e41c4537ebaedf23c6c6ef3bc826c15dfcd0f46150d07b5f533502013294  tools/train-gcc' | sha256sum -c -
    mkdir "$WORK"
    cp "$here/training.cc" "$WORK/"
    pkg-config --modversion Qt5Core >reports/qt-version
    (cd "$here" && sha256sum training.cc train.patch) >reports/training.sha256
    patch --batch -F0 -p1 <"$here/train.patch"
fi
if [[ $mode != train ]]; then
    diff -U0 --label a/tools/build-gcc --label b/tools/build-gcc "$src/tools/build-gcc" tools/build-gcc >reports/host.diff || test $? = 1
fi
cp -a --reflink=auto "$training" "$TRAIN_SRC"
if [[ $mode == full ]]; then
    bundle="$src/dist/igcc_0.4.1~exp3_amd64_source.tar.gz"
    echo "7467cbbfbe4dcc308da19d490b89a6996c984ec9d94476e8020eb8a8a401824f  $bundle" | sha256sum -c -
    mkdir source
    tar --no-same-owner -xzf "$bundle" --strip-components=1 -C source
    cmp "$portable/compiler.profdata" source/compiler.profdata
    cmp "$src/tools/build-gcc" source/tools/build-gcc
    cp tools/build-gcc source/tools/build-gcc
    echo "$(date -u +%T) full LTO with the original PGO profile"
    (ulimit -v 22020096 && bash source/tools/replay-profile --no-bolt) >optimize.log 2>&1 ||
        { tail -10 optimize.log; exit 1; }
    grep -q -- '-flto=full' "$WORK/optimize.log"
    grep -q -- '--lto-partitions=4' "$WORK/optimize.log"
    # The input executable changed. Train BOLT again, never use the old offsets.
    mv "$WORK/bolt" "$WORK/archived-bolt"
else
    for phase in prepare instrument train optimize
    do
        echo "$(date -u +%T) $phase"
        bash tools/build-gcc "$phase" >"$phase.log" 2>&1 || { tail -10 "$phase.log"; exit 1; }
    done
fi
echo "$(date -u +%T) bolt"
JOBS=5 bash tools/bolt-experiment >bolt.log 2>&1
for variant in portable "$mode"
do
    if [[ $variant = portable ]]; then dir=$portable; else dir=$WORK; fi
    (cd "$dir/src" && sha256sum -c "$lab/patches/gcc14-amd64.sha256")
    (cd "$dir" && sha256sum compiler.profdata build/gcc/cc1{,plus} bolt/final/cc1{,plus}) > "reports/$variant.build"
done
bash "$here/paired.sh" "$src" "$archive" "$portable/bolt/final" "$WORK/bolt/final" "$mode"
