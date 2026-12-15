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
