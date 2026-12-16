#!/usr/bin/env bash
# OpenSSL 3.5.4. Keep the upstream release flags and native code generators.
set -euo pipefail
export LC_ALL=C CCACHE_DISABLE=1 IGCC_CACHE=0
: "${SRC:?}" "${CC:?}" "${CXX:?}" "${JOBS:?}"

case "${1-}" in
    configure)
        unset CFLAGS CXXFLAGS CPPFLAGS LDFLAGS CROSS_COMPILE
        case "$(uname -m)" in
            x86_64) target=linux-x86_64 ;;
            aarch64) target=linux-aarch64 ;;
            *) echo "Unsupported OpenSSL build architecture" >&2; exit 2 ;;
        esac
        perl "$SRC/Configure" "$target" --release shared no-tests no-docs
        grep -E '^(CC|CXX|CFLAGS|CROSS_COMPILE)=' Makefile
        ;;
    build)
        make -j"$JOBS" --output-sync=target V=1 build_sw
        ;;
    check)
        # Resolve both libraries from this build without installing anything.
        test -s libcrypto.so.3
        test -s libssl.so.3
        version=$(OPENSSL_CONF=/dev/null LD_LIBRARY_PATH="$PWD" ./apps/openssl version)
        printf '%s\n' "$version"
        [[ $version == "OpenSSL 3.5.4 "*"(Library: OpenSSL 3.5.4 "*")" ]]
        ;;
    *) exit 2 ;;
esac
