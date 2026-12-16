#!/usr/bin/env bash
# oneTBB 2022.2.0. Keep the allocator and its preloadable proxy in the build.
set -euo pipefail
export LC_ALL=C IGCC_CACHE=0 CCACHE_DISABLE=1
unset CFLAGS CXXFLAGS CPPFLAGS LDFLAGS CMAKE_C_COMPILER_LAUNCHER CMAKE_CXX_COMPILER_LAUNCHER
case "${1:-}" in
    configure)
        cmake -S "$SRC" -B . -G Ninja \
            "-DCMAKE_CXX_COMPILER=$CXX" -DCMAKE_CXX_STANDARD=17 \
            -DCMAKE_BUILD_TYPE=Release '-DCMAKE_CXX_FLAGS_RELEASE=-O0 -DNDEBUG' \
            -DCMAKE_LINKER_TYPE=MOLD -DCMAKE_EXPORT_COMPILE_COMMANDS=ON \
            -DCMAKE_COMPILE_WARNING_AS_ERROR=OFF -DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON \
            -DCMAKE_UNITY_BUILD=OFF -DBUILD_SHARED_LIBS=ON \
            -DTBB_OUTPUT_DIR_BASE=lib -DTBB_ENABLE_IPO=OFF -DTBB_STRICT=OFF \
            -DTBB_DISABLE_HWLOC_AUTOMATIC_SEARCH=ON -DTBB_INSTALL=OFF \
            -DTBB_TEST=OFF -DTBB_EXAMPLES=OFF
        ;;
    build)
        ninja -j"$JOBS" -v all
        ;;
    check)
        lib="$PWD/lib_release"
        test -s "$lib/libtbbmalloc_proxy.so"
        "$CXX" -std=c++17 -O0 -DNDEBUG -pthread -fuse-ld=mold -I"$SRC/include" \
            "$(dirname "$0")/onetbb.cpp" "$lib/libtbb.so" "$lib/libtbbmalloc.so" -o check-tbb
        LD_LIBRARY_PATH="$lib" ./check-tbb
        ;;
    *) echo "usage: $0 configure|build|check" >&2; exit 2 ;;
esac
