#!/usr/bin/env bash
# Run inside the offline build environment, with the source root as cwd.
set -euo pipefail
umask 077
export LC_ALL=C CCACHE_DISABLE=1 IGCC_CACHE=0 PYTHONDONTWRITEBYTECODE=1
export QT_QPA_PLATFORM=offscreen NINJA_STATUS='[%f/%t %e] '
case "$PWD" in *[[:space:]]*) echo "Use a build root without whitespace" >&2; exit 2;; esac
project=$1
which=$2
action=$3
shift 3
case "$which" in
    gcc) cc=/usr/bin/gcc; cxx=/usr/bin/g++ ;;
    clang) cc=/usr/bin/clang-19; cxx=/usr/bin/clang++-19 ;;
    igcc) cc=/usr/bin/igcc; cxx=/usr/bin/ig++ ;;
    *) exit 2 ;;
esac
if [[ -n ${IGCC_BENCH_CC:-} || -n ${IGCC_BENCH_CXX:-} ]]; then
    cc=${IGCC_BENCH_CC:?both compilers required}
    cxx=${IGCC_BENCH_CXX:?both compilers required}
    [[ $cc == /* && $cxx == /* && -x $cc && -x $cxx ]]
fi
jobs=${JOBS:-10}
[[ "$jobs" =~ ^[1-9][0-9]*$ ]] || exit 2
label=$project-$which
out="$PWD/results"
mkdir -p "$out"
case "$project" in
    real) src=src
        opts=(-DFEATURE_precompile_header=OFF
              -DFEATURE_ccache=OFF
              -DFEATURE_unity_build=OFF
              -DQT_BUILD_TESTS=ON
              -DQT_BUILD_TESTS_BY_DEFAULT=ON
              -DQT_BUILD_EXAMPLES=ON
              -DQT_BUILD_EXAMPLES_BY_DEFAULT=ON
              -DQT_BUILD_EXAMPLES_AS_EXTERNAL_PROJECTS=OFF
              -DQT_BUILD_BENCHMARKS=ON
              -DQT_BUILD_SUBMODULES='qtbase;qtshadertools;qtsvg;qtdeclarative;qttools;qtmultimedia;qtquicktimeline'
              -DBUILD_WITH_PCH=OFF
              "-DCMAKE_INSTALL_PREFIX=$PWD/install"
              -DCMAKE_DISABLE_FIND_PACKAGE_Clang=TRUE
              -DCMAKE_DISABLE_FIND_PACKAGE_LLVM=TRUE
              -DFEATURE_clang=OFF
              -DFEATURE_assistant=OFF) ;;
    ide) src=ide
        opts=(-DBUILD_WITH_PCH=OFF
              -DBUILD_QBS=OFF
              -DWITH_TESTS=OFF
              -DBUILD_TESTS_BY_DEFAULT=ON
              -DWITH_QMLDESIGNER=ON
              -DWITH_CCACHE_SUPPORT=OFF
              -DWITH_SCCACHE_SUPPORT=OFF
              -DWITH_DOCS=OFF
              -DFETCHCONTENT_FULLY_DISCONNECTED=ON
              "-DCMAKE_INSTALL_PREFIX=$PWD/ide-install"
              -DCMAKE_DISABLE_FIND_PACKAGE_Clang=TRUE
              -DCMAKE_DISABLE_FIND_PACKAGE_LLVM=TRUE
              -DCLANG_FORMAT_LIB=clangFormat
              -DBUILD_PLUGIN_DESIGNER=OFF) ;;
    *) exit 2 ;;
esac
case "$action" in
    configure)
        test ! -e "$label" || { echo "$label already exists" >&2; exit 2; }
        cmake -S "$src" -B "$label" -G Ninja -DCMAKE_BUILD_TYPE=Debug \
            -DCMAKE_C_FLAGS_DEBUG=-O0 -DCMAKE_CXX_FLAGS_DEBUG=-O0 \
            "-DCMAKE_C_COMPILER=$cc" "-DCMAKE_CXX_COMPILER=$cxx" \
            -DCMAKE_LINKER_TYPE=MOLD -DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON \
            -DCMAKE_UNITY_BUILD=OFF -DCMAKE_EXPORT_COMPILE_COMMANDS=ON \
            "${opts[@]}" >"$out/$label.log" 2>&1
        ;;
    build)
        # Do not mix timings from a failed or interrupted attempt into a clean run.
        test ! -e "$label/.ninja_log" && test ! -e "$out/$label-build.time" || exit 2
        goal=${1:-all}
        [[ $goal == all || $goal == Core ]]
        /usr/bin/time -v -o "$out/$label-build.time" ninja -C "$label" "-j$jobs" "$goal" \
            >"$out/$label-build.log" 2>&1
        cp "$label/.ninja_log" "$out/$label.ninja_log"
        ;;
    incremental) /usr/bin/time -v ninja -C "$label" "-j$jobs" "$@" ;;
    *) echo "Usage: bash run.sh real|ide gcc|igcc|clang configure|build|incremental" >&2; exit 2 ;;
esac
