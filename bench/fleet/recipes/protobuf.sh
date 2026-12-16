#!/usr/bin/env bash
# Protobuf v21.12 includes generated runtime sources and its own protoc.
set -euo pipefail
export LC_ALL=C IGCC_CACHE=0 CCACHE_DISABLE=1
unset CFLAGS CXXFLAGS CPPFLAGS LDFLAGS CMAKE_C_COMPILER_LAUNCHER CMAKE_CXX_COMPILER_LAUNCHER
case "${1:-}" in
    configure)
        cmake -S "$SRC" -B . -G Ninja \
            "-DCMAKE_C_COMPILER=$CC" "-DCMAKE_CXX_COMPILER=$CXX" \
            -DCMAKE_BUILD_TYPE=Release '-DCMAKE_C_FLAGS_RELEASE=-O0 -DNDEBUG' \
            '-DCMAKE_CXX_FLAGS_RELEASE=-O0 -DNDEBUG' -DCMAKE_CXX_STANDARD=11 \
            -DCMAKE_LINKER_TYPE=MOLD -DCMAKE_EXPORT_COMPILE_COMMANDS=ON \
            -DCMAKE_COMPILE_WARNING_AS_ERROR=OFF -DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON \
            -DCMAKE_UNITY_BUILD=OFF -Dprotobuf_BUILD_SHARED_LIBS=ON \
            -Dprotobuf_BUILD_PROTOC_BINARIES=ON -Dprotobuf_WITH_ZLIB=OFF \
            -Dprotobuf_BUILD_TESTS=OFF -Dprotobuf_BUILD_EXAMPLES=OFF \
            -Dprotobuf_BUILD_CONFORMANCE=OFF -Dprotobuf_INSTALL=OFF
        ;;
    build)
        ninja -j"$JOBS" -v all
        ;;
    check)
        for lib in libprotobuf-lite.so libprotobuf.so libprotoc.so; do test -s "$lib"; done
        mkdir -p smoke
        cat > smoke/probe.proto <<'PROTO'
syntax = "proto3";
package fleet;
message Probe {
  uint32 id = 1;
  string name = 2;
}
PROTO
        export LD_LIBRARY_PATH="$PWD"
        ./protoc --version
        ./protoc -I smoke --cpp_out=smoke smoke/probe.proto
        printf 'id: 150\nname: "igcc"\n' > smoke/expected.txt
        ./protoc -I smoke --encode=fleet.Probe smoke/probe.proto < smoke/expected.txt > smoke/wire
        printf '\010\226\001\022\004igcc' | cmp - smoke/wire
        ./protoc -I smoke --decode=fleet.Probe smoke/probe.proto < smoke/wire | cmp - smoke/expected.txt
        "$CXX" -std=c++11 -O0 -DNDEBUG -pthread -fuse-ld=mold -I"$SRC/src" -Ismoke \
            "$(dirname "$0")/protobuf.cpp" smoke/probe.pb.cc "$PWD/libprotobuf.so" -o smoke/check-proto
        smoke/check-proto < smoke/wire
        ;;
    *) echo "usage: $0 configure|build|check" >&2; exit 2 ;;
esac
