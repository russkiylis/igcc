#!/usr/bin/env python3
"""Track source coordinates and nop instructions before and after GCC exits CFG layout."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys


SOURCE = r'''#include <cassert>
extern "C" int use(int);
extern "C" [[noreturn]] void failed();
#define CHECK(c) (static_cast<bool>(c) ? void(0) : failed())
#define CASE(n) case n: return use(x + n);
extern "C" int pad(int n) { return n; }
extern "C" int plain(int x) {
  CHECK(use(x) > 0);
  return use(x);
}
extern "C" int no_call(int x) {
  CHECK(x > 0 && "message");
  return use(x);
}
extern "C" int with_message(int x) {
  CHECK(use(x) > 0 && "message");
  return use(x);
}
extern "C" int with_true(int x) {
  CHECK(use(x) > 0 && true);
  return use(x);
}
extern "C" int literal(int x) {
  (static_cast<bool>(use(x) > 0 && "message") ? void(0) : failed());
  return use(x);
}
extern "C" int checked(int x) {
  assert(use(x) > 0);
  return use(x);
}
extern "C" int explained(int x) {
  assert(use(x) > 0 && "message");
  return use(x);
}
extern "C" int macro_switch(int x) {
  switch (x) {
    CASE(0)
    CASE(1)
    default: __builtin_unreachable();
  }
}
'''
FUNCTIONS = tuple(re.findall(r'extern "C" int (\w+)\(int x\)', SOURCE))
PHASES = ("reginfo", "outof_cfglayout", "final")


def listing(text):
    counts = {}
    active = None
    for line in text.splitlines():
        if match := re.fullmatch(r"\s*[0-9a-f]+ <_?(\w+)>:", line):
            active = match[1] if match[1] in FUNCTIONS else None
            if active:
                counts[active] = 0
        elif active and re.search(r"^\s*[0-9a-f]+:\s+(?:[0-9a-f]{2,8}\s+)+nop\s*$", line):
            counts[active] += 1
    if set(counts) != set(FUNCTIONS):
        raise ValueError("incomplete objdump")
    return counts


def rtl(text):
    blocks = {}
    for block in text.split(";; Function ")[1:]:
        name = block.split()[0]
        if name not in FUNCTIONS:
            continue
        sites = sorted({tuple(map(int, pair)) for pair in re.findall(r'"probe\.cpp":(\d+):(\d+)', block)})
        nop_sites = []
        for insn in re.findall(r"^\(insn\b.*?(?=^\(|\Z)", block, re.M | re.S):
            if ("UNSPEC_NOP)" in insn or "{nop}" in insn
                    or re.match(r"^\(insn\s+[\d ]+\(const_int 0 \[0\]\)", insn)):
                match = re.search(r'"probe\.cpp":(\d+):(\d+)', insn)
                nop_sites.append(list(map(int, match.groups())) if match else None)
        blocks[name] = dict(sites=sites, nops=nop_sites)
    if set(blocks) != set(FUNCTIONS):
        raise ValueError("incomplete RTL dump")
    return blocks


def run(dest, cxx, objdump):
    dest.mkdir(mode=0o700)
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "HOME": str(dest), "TMPDIR": str(dest),
           "SOURCE_DATE_EPOCH": "1760000000", "CCACHE_DISABLE": "1", "IGCC_DISABLE": "1"}

    def call(*args):
        return subprocess.run(args, env=env, cwd=dest, check=True, stdout=subprocess.PIPE, text=True).stdout

    (dest/"probe.cpp").write_text(SOURCE)
    flags = [cxx, "-std=c++20", "-O0", "-g0", "-fPIC", "-ffunction-sections"]
    call(*flags, "-E", "probe.cpp", "-o", "probe.ii")
    result = dict(machine=os.uname().machine, version=call(cxx, "-dumpfullversion").strip(),
                  source=sha256(SOURCE.encode()).hexdigest(), trials={})
    for mode, source in (("direct", "probe.cpp"), ("via", "probe.ii")):
        call(*flags, "-fdump-rtl-all", "-c", source, "-o", mode+".o")
        assembly = call(objdump, "-d", mode+".o")
        (dest/(mode+".asm")).write_text(assembly)
        record = result["trials"][mode] = {"nops": listing(assembly)}
        for phase in PHASES:
            path, = dest.glob(mode+".*r."+phase)
            record[phase] = rtl(path.read_text())
    (dest/"summary.json").write_text(json.dumps(result, indent=2)+"\n")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path, help="new private directory")
    parser.add_argument("--cxx", default="/usr/bin/g++-14")
    parser.add_argument("--objdump", default="/usr/bin/objdump")
    args = parser.parse_args()
    try:
        result = run(args.out.resolve(), args.cxx, args.objdump)
        for mode, record in result["trials"].items():
            print(mode, record["nops"])
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(exc, file=sys.stderr)
        sys.exit(1)
