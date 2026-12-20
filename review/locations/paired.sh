#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Compare packaged, stripped, post-BOLT frontends. Never install a package here.
set -euo pipefail
export LC_ALL=C
umask 077
repo=$(cd "$(dirname "$0")/../.." && pwd)
base=$(realpath -e "$1")
archive=$(realpath -e "$2")
pilot=$(realpath -e "$3")
exp1=$(realpath -e "$4")
exp3=$(realpath -e "$5")
work="$base/packages"
mkdir "$work"
mkdir "$work"/{results,frontends,drivers}
ln -s "$base/upstream" "$work/upstream"
for name in pilot exp1 exp3
do
    pkg=${!name}
    case $name in
        pilot) version=0.4.0 ;;
        exp1) version=0.4.1~exp1 ;;
        exp3) version=0.4.1~exp3 ;;
    esac
    test "$(dpkg-deb -f "$pkg" Package)" = igcc
    test "$(dpkg-deb -f "$pkg" Version)" = "$version"
    test "$(dpkg-deb -f "$pkg" Architecture)" = amd64
    dpkg-deb -x "$pkg" "$work/$name"
    src="$work/$name/usr/libexec/igcc/14"
    dir="$work/frontends/$name"
    mkdir "$dir"
    for exe in cc1 cc1plus
    do
        test -x "$src/$exe"
        ln -s "$src/$exe" "$dir/$exe"
    done
    ln -s "$(/usr/bin/g++-14 -print-prog-name=g++-mapper-server)" "$dir/g++-mapper-server"
    (cd "$dir" && sha256sum cc1 cc1plus) > "$work/results/$name.sha256"
    (cd "$(dirname "$pkg")" && sha256sum "$(basename "$pkg")") >> "$work/results/$name.sha256"
    drv="$work/drivers/$name"
    printf '%s\n' '#!/bin/bash' >"$drv"
    printf 'export COMPILER_PATH=%q\n' "$dir" >>"$drv"
    printf '%s\n' 'exec /usr/bin/g++ "$@"' >>"$drv"
    chmod 0700 "$drv"
    test "$("$drv" -print-prog-name=cc1plus)" -ef "$src/cc1plus"
done
cd "$work"
python3 -B -u "$repo/bench/github/quick.py" run "$archive" results/qt.json \
    --base drivers/exp1 --candidate drivers/exp3 --rounds 4
python3 -B -u "$repo/review/gc/measure.py" . results/speed.json \
    --variants pilot exp1 exp3 --case ninja --case fmt --case eigen --case channel \
    --mode syntax --mode debug --rounds 6
