# Shared by the build scripts. These variables affect the compiler build
# only. The installed commands always use GCC as their compiler.
if [ -z "${IGCC_HOST:-}" ] && [ -n "${WORK:-}" ] && [ -f "$WORK/host" ]; then
    IGCC_HOST=$(cat "$WORK/host")
fi
: "${IGCC_HOST:=clang}"
case "$IGCC_HOST" in
    clang) work=${WORK:-/var/tmp/igcc/llvm-pgo} ;;
    gcc)   work=${WORK:-/var/tmp/igcc/pgo} ;;
    *) echo 'IGCC_HOST must be gcc or clang' >&2; exit 2 ;;
esac
case "$work" in /*) ;; *) echo 'WORK must be absolute' >&2; exit 2 ;; esac
export IGCC_HOST

igcc_fail() {
    echo "$*" >&2
    exit 1
}

# Keep this file usable by /bin/sh before install-build-deps has installed GCC.
# Call explicitly in native build or packaging steps.
igcc_native_target() {
    arch=$(dpkg --print-architecture)
    case "$arch" in
        arm64) target=aarch64-linux-gnu ;;
        amd64) target=x86_64-linux-gnu ;;
        *) echo "Unsupported native Debian architecture: $arch" >&2; return 1 ;;
    esac
}

igcc_check_drivers() {
    igcc_native_target
    for driver in gcc g++; do
        if [ "$("$driver" -dumpmachine)" != "$target" ] ||
           [ "$("$driver" -dumpfullversion)" != 14.2.0 ]; then
            echo "Expected Debian $driver 14.2.0 for $target" >&2
            return 1
        fi
    done
}

# Archives and compiler trees made before the amd64 port were arm64 only.
igcc_check_target() {
    if [ -f "$1/target" ]; then
        if [ "$(cat "$1/target")" = "$target" ]; then return 0; fi
    elif [ "$arch" = arm64 ]; then
        return 0
    fi
    echo "Expected a $target build or profile in $1" >&2
    return 1
}

# The shared set describes the final arm64 tree. The amd64-only changes
# also modify files from that set, so check exactly one final manifest.
igcc_check_sources() (
    manifest=gcc14.sha256
    if [ "$arch" = amd64 ]; then
        manifest=gcc14-amd64.sha256
        for change in amd64-scanner amd64-memory; do
            [ -f "$work/stamps/igcc-$change" ] ||
                igcc_fail "Missing $change in WORK. Use a fresh compiler tree."
        done
    fi
    (cd "$work/src" && sha256sum -c -) <"$1/$manifest"
)
