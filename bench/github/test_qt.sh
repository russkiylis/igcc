#!/usr/bin/env bash
# Run from the parent of real-gcc and real-igcc, inside the offline Linux lab.
set -euo pipefail
umask 077
case "$1" in gcc|igcc|clang) tomatch=$1 ;; *) exit 2;; esac
base=$PWD/real-$tomatch
out=$2
mkdir -p "$out"
out=$(cd "$out" && pwd -P)
export LC_ALL=C.UTF-8 QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software
# loadFromQrc() needs the ahead-of-time QML code embedded in the binary.
# Disabling the QML disk cache globally also prevents this code from loading.
unset QML_DISABLE_DISK_CACHE QML_FORCE_DISK_CACHE QML_DISK_CACHE
export QML_DISK_CACHE_PATH="$out/qmlcache"
export XDG_RUNTIME_DIR="$out/runtime" XDG_CACHE_HOME="$out/cache" XDG_CONFIG_HOME="$out/config"
mkdir -p "$XDG_RUNTIME_DIR" "$XDG_CACHE_HOME" "$XDG_CONFIG_HOME"
mkdir "$QML_DISK_CACHE_PATH"
export LD_LIBRARY_PATH="$base/qtbase/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export QML_IMPORT_PATH="$base/qtbase/qml"
export QT_PLUGIN_PATH="$base/qtbase/plugins"
app="$base/qtdeclarative/tests/auto/qml/qqmlengine/tst_qqmlengine"
ldd "$app" >"$out/ldd.log"
grep -F "libQt6Qml.so.6 => $base/qtbase/lib/" "$out/ldd.log"
grep -F "libQt6Core.so.6 => $base/qtbase/lib/" "$out/ldd.log"
if grep -F 'not found' "$out/ldd.log"; then exit 3; fi

names=(qstring qobject qlist qthread qthreadpool qfuture qsharedpointer
       qjsengine qjsvalue qjsmanagedvalue qjsprimitivevalue
       qqmlengine qqmlcomponent qqmlmetatype qqmlapplicationengine qqmlfile
       qqmlerror qqmlincubator qqmlmetaobject qqmllistreference
       geometry qquickdeferred qquickapplicationwindow qquickcolor)
pattern="^tst_($(IFS='|'; echo "${names[*]}"))$"
ctest --test-dir "$base" -N -R "$pattern" >"$out/list.log"
grep -Fx "Total Tests: ${#names[@]}" "$out/list.log"
ctest --test-dir "$base" -j1 --timeout 120 -R "$pattern" --no-tests=error \
    --output-on-failure --output-junit "$out/result.xml" >"$out/ctest.log" 2>&1 || {
    tail -18 "$out/ctest.log" | cut -c1-180
    exit 1
}
tail -5 "$out/ctest.log"
