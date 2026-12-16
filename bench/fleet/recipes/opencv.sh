#!/usr/bin/env bash
# OpenCV 4.11.0. Use bundled zlib and libpng. No network codecs, GUI or DNN.
set -euo pipefail
export LC_ALL=C IGCC_CACHE=0 CCACHE_DISABLE=1
unset CFLAGS CXXFLAGS CPPFLAGS LDFLAGS CMAKE_C_COMPILER_LAUNCHER CMAKE_CXX_COMPILER_LAUNCHER
modules=(stitching objdetect video photo ml calib3d features2d flann imgcodecs imgproc core)
case "${1:-}" in
    configure)
        # OpenCV creates .cache/.gitignore even when nothing is downloaded.
        export OPENCV_DOWNLOAD_PATH="$PWD/downloads"
        disabled=()
        for opt in ADE IPP ITT CAROTENE OPENCL TBB OPENMP EIGEN LAPACK PROTOBUF FLATBUFFERS \
                   GTK VTK FFMPEG GSTREAMER V4L VA VA_INTEL OBSENSOR \
                   AVIF JPEG JASPER OPENJPEG WEBP TIFF OPENEXR; do
            disabled+=("-DWITH_$opt=OFF")
        done
        # Keep the native baseline, skip redundant SIMD variants on the small host.
        cmake -S "$SRC" -B . -G Ninja \
            "-DCMAKE_C_COMPILER=$CC" "-DCMAKE_CXX_COMPILER=$CXX" \
            -DCMAKE_BUILD_TYPE=Release '-DCMAKE_C_FLAGS_RELEASE=-O0 -DNDEBUG' \
            '-DCMAKE_CXX_FLAGS_RELEASE=-O0 -DNDEBUG' -DCMAKE_CXX_STANDARD=17 \
            -DCMAKE_LINKER_TYPE=MOLD -DCMAKE_EXPORT_COMPILE_COMMANDS=ON \
            -DCMAKE_COMPILE_WARNING_AS_ERROR=OFF -DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON \
            -DCMAKE_UNITY_BUILD=OFF -DBUILD_SHARED_LIBS=ON \
            "-DBUILD_LIST=$(IFS=,; echo "${modules[*]}")" -DCPU_DISPATCH:STRING= \
            -DOPENCV_WARNINGS_ARE_ERRORS=OFF -DENABLE_PRECOMPILED_HEADERS=OFF \
            -DENABLE_CCACHE=OFF -DENABLE_LTO=OFF -DENABLE_THIN_LTO=OFF \
            -DOPENCV_PYTHON_SKIP_DETECTION=ON -DBUILD_opencv_apps=OFF -DBUILD_JAVA=OFF \
            -DBUILD_TESTS=OFF -DBUILD_PERF_TESTS=OFF -DBUILD_EXAMPLES=OFF \
            -DBUILD_ZLIB=ON -DBUILD_PNG=ON -DWITH_PNG=ON "${disabled[@]}"
        ;;
    build)
        ninja -j"$JOBS" -v all
        ;;
    check)
        headers=(-I"$PWD")
        libraries=()
        for name in "${modules[@]}"; do
            headers+=("-I$SRC/modules/$name/include")
            libraries+=("$PWD/lib/libopencv_$name.so")
        done
        "$CXX" -std=c++17 -O0 -DNDEBUG -pthread -fuse-ld=mold "${headers[@]}" \
            "$(dirname "$0")/opencv.cpp" "${libraries[@]}" -o check-opencv
        LD_LIBRARY_PATH="$PWD/lib" ./check-opencv
        ;;
    *) echo "usage: $0 configure|build|check" >&2; exit 2 ;;
esac
