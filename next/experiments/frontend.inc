#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Source from an experiment's build script, then call
# frontend_trial UNIT TRIAL_NAME work new-output [base|TRIAL_NAME].
# The local generate.py accepts GCC_SOURCE PRIVATE_CC [--base].
set -euo pipefail
umask 077

frontend_trial() {
    [[ $# == 4 || $# == 5 ]] || return 2
    local unit=$1 trial=$2 mode=${5:-$2}
    [[ $unit =~ ^[a-z][a-z0-9-]*$ && $trial =~ ^[a-z][a-z0-9-]*$ && $trial != base ]]
    [[ $mode == base || $mode == "$trial" ]] || return 2
    local here work out native flags link jobs=${JOBS:-2}
    local prefix=/usr/lib/igcc/toolchains/16
    local -a options=() common
    export LC_ALL=C PYTHONDONTWRITEBYTECODE=1
    unset GCC_EXEC_PREFIX COMPILER_PATH LIBRARY_PATH
    here=$(dirname "$(realpath "$0")")
    work=$(realpath "$3")
    out=$(realpath -m "$4")
    native="$work/native"
    [[ $EUID -ne 0 && $jobs =~ ^([1-9]|1[0-2])$ ]]
    [[ $work =~ ^/[[:alnum:]_./-]+$ && $out =~ ^/[[:alnum:]_./-]+$ ]]
    [[ "$out" != "$native"/* && "$out" != "$work/src-igcc"/* ]]
    [[ ! -e "$4" && ! -L "$4" ]] || return 2
    test -s "$native/compiler.profdata"
    test -x "$native/optimized/gcc/cc1plus"
    test "$("$prefix/bin/g++" -dumpmachine)" = x86_64-linux-gnu
    test "$("$prefix/bin/g++" -dumpfullversion)" = 16.2.0
    mkdir "$out"
    if [[ $mode == base ]]; then options+=(--base); fi
    python3 -B "$here/generate.py" "$work/src-igcc" "$out/$unit.cc" "${options[@]}"
    export TMPDIR="$out"
    mkdir "$out/thin-cache"
    if test -d "$native/thin-cache"; then
        cp -a --reflink=auto "$native/thin-cache/." "$out/thin-cache/"
    fi
    flags="-O3 -g0 -march=x86-64 -mtune=generic -fno-semantic-interposition -fprofile-use=$native/compiler.profdata -flto=thin -ffunction-sections -fdata-sections"
    link="-fuse-ld=lld-19 -Wl,--emit-relocs,--threads=$jobs,--thinlto-jobs=$jobs,--thinlto-cache-dir=$out/thin-cache"
    common=(-j"$jobs" -f Makefile -f "$here/../specializations/trial.mk" -o Makefile -o mddeps.mk DEPFILES=
            OUT="$out" CC=clang-19 CXX=clang++-19 CFLAGS="$flags" CXXFLAGS="$flags" LDFLAGS="$link")
    make -C "$native/optimized/gcc" "${common[@]}" UNIT="$unit" igcc-trial >"$out/build.log" 2>&1 || {
        grep -m5 -E 'error:|undefined symbol' "$out/build.log" | cut -c1-220 || true
        return 1
    }
    printf '#!/bin/sh\nexec %s/bin/g++ -B%s/ "$@"\n' "$prefix" "$out" >"$out/cxx"
    chmod 700 "$out/cxx"
    test "$("$out/cxx" -print-prog-name=cc1plus)" = "$out/cc1plus"
    (cd "$out" && sha256sum "$unit.cc" "$unit.o" cc1plus cxx "$native/compiler.profdata" | tee binary.sha256)
}
