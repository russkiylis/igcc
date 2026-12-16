#!/usr/bin/env bash
# FFmpeg n7.1.1, native out-of-tree build. ffplay would require SDL2.
set -euo pipefail
export LC_ALL=C CCACHE_DISABLE=1 IGCC_CACHE=0
: "${SRC:?}" "${CC:?}" "${CXX:?}" "${JOBS:?}"

case "${1-}" in
    configure)
        unset CFLAGS CXXFLAGS CPPFLAGS LDFLAGS
        "$SRC/configure" --cc="$CC" --cxx="$CXX" --ld="$CC" \
            --host-cc="$CC" --host-ld="$CC" \
            --disable-autodetect --disable-network --disable-x86asm \
            --disable-doc --disable-ffplay --disable-debug --optflags=-O1
        grep -E '^(CC|CXX|HOSTCC|LD|CFLAGS|HOSTCFLAGS)=' ffbuild/config.mak
        ;;
    build)
        # Use the release from this archive even inside another Git checkout.
        make -j"$JOBS" --output-sync=target V=1 REVISION="$(<"$SRC/RELEASE")" all
        ;;
    check)
        ./ffmpeg -version
        ./ffprobe -version
        ./ffmpeg -nostdin -v error -y -f lavfi -i sine=sample_rate=8000:duration=0.125 \
            -threads 1 -c:a pcm_s16le smoke.wav
        stream=$(./ffprobe -v error -select_streams a:0 \
            -show_entries stream=codec_name,sample_rate,channels,duration_ts \
            -of default=noprint_wrappers=1 smoke.wav)
        printf '%s\n' "$stream"
        for field in codec_name=pcm_s16le sample_rate=8000 channels=1 duration_ts=1000; do
            grep -Fxq "$field" <<< "$stream"
        done
        ;;
    *) exit 2 ;;
esac
