#!/bin/bash
set -euo pipefail
export LC_ALL=C
work=$(realpath "${1:?native WORK}")
out=$(realpath -m "${2:?new result directory}")
upstream=$(realpath "${3:?upstream directory}")
timing=$(realpath "${4:?timing.py}")
test -f "$work/optimize.ok"
test -s "$work/optimize.log"
test -f "$timing"
mkdir "$out"
cd "$out"
src="$work/src/libbacktrace"
test "$(gcc -dumpmachine)" = x86_64-linux-gnu
printf 'int i; int main(void){return i;}\n' >conftest.c
for flags in '-fno-lto' '-flto=thin';do
  clang-19 -O3 "$flags" -c conftest.c -o conftest.o
  echo "$flags $(od -t x1 -N4 -An conftest.o) filetype=$(awk -f "$src/filetype.awk" conftest.o)"
done |tee magic.txt
clang-19 -O3 -fno-lto -c conftest.c -o host.o
format=$(awk -f "$src/filetype.awk" host.o)
test "$format" = elf64
mkdir lib
cd lib
flags=$(sed -n 's/^CFLAGS = //p' "$work/build/libbacktrace/Makefile")
test -n "$flags"
CC=clang-19 CFLAGS="$flags" LDFLAGS="-fuse-ld=lld-19" libbacktrace_cv_sys_filetype="$format" "$src/configure" --disable-shared --enable-static >configure.log 2>&1 || { tail -8 configure.log; exit 2; }
grep -E '^(BACKTRACE_SUPPORTED|FORMAT_FILE|libbacktrace_cv_sys_filetype)' config.log
grep -q '^#define BACKTRACE_SUPPORTED 1' backtrace-supported.h
make -j2 libbacktrace.la >make.log 2>&1 || { tail -12 make.log |cut -c1-145;exit 3; }
cd "$out"
mkdir with-elf
python3 -B - "$work" "$out" <<'PY'
from pathlib import Path
import shlex, subprocess as sp,sys,re,json
work,out=map(Path,sys.argv[1:])
s=(work/'optimize.log').read_text(errors='replace').replace(chr(92)+'\n',' ')
l,=[x for x in s.splitlines() if x.startswith('/usr/bin/time -v clang++-19 ') and ' -o cc1plus ' in x]
cmd=shlex.split(l)[2:]
inc='../libbacktrace/.libs/libbacktrace.a'
assert cmd[0]=='clang++-19' and cmd.count(inc)==1 and cmd.count('-o')==1 and cmd[cmd.index('-o')+1]=='cc1plus'
cmd[cmd.index('-o')+1]=str(out/'with-elf/cc1plus')
cmd[cmd.index(inc)]=str(out/'lib/.libs/libbacktrace.a')
(out/'link.json').write_text(json.dumps(cmd))
with (out/'link.log').open('w') as log:
 r=sp.run(cmd, cwd=work/'build/gcc', stdout=log, stderr=sp.STDOUT)
if r.returncode:
 print((out/'link.log').read_text()[-860:])
 sys.exit(r.returncode)
PY
mkdir stripped original
ln -s "$work/build/gcc/cc1plus" original/cc1plus
install -s -m755 with-elf/cc1plus stripped/cc1plus
for target in original with-elf stripped;do
  exe=$out/$target/cc1plus
  sha256sum "$exe" | tee "$target.sha256"
  stat -Lc '%s' "$exe"
  if COMPILER_PATH="$out/$target" /usr/bin/g++ -std=gnu++20 -O0 -fdiagnostics-color=never -frandom-seed=igcc -fmax-errors=5 -c "$work/src/gcc/testsuite/g++.dg/cpp0x/vt-88982.C" -o "$target.o" >"$target.log" 2>&1;then exit 5;fi
  head -6 "$target.log"|cut -c1-124
  echo "stack $target $(grep -c '^0x' "$target.log" || true)"
done
cd "$out"
ln -s "$upstream" upstream
mkdir -p frontends/unknown frontends/elf
install -s -m755 "$work/build/gcc/cc1plus" frontends/unknown/cc1plus
cp -p stripped/cc1plus frontends/elf/
if [[ -e /work/stage031/usr/libexec/igcc/14/cc1plus ]]; then cmp frontends/unknown/cc1plus /work/stage031/usr/libexec/igcc/14/cc1plus; fi
sha256sum frontends/*/cc1plus >front.sha256
stat -c '%s %n' frontends/*/cc1plus |tee sizes.txt
python3 -B "$timing" "$out" "$out/paired.json" --base unknown --candidate elf --qt --case project --mode syntax --mode debug --rounds 4 |tee timing.log
