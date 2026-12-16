#!/usr/bin/env python3
"""Isolate an extra nop with plain G++ and a preprocessed source, no Qt, igcc or ccache."""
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

// Some Mach-O tools display a temporary symbol at section offset zero.
extern "C" int pad(int n) { return n; }
extern "C" int checked(int x) {
  assert(x > 0);
  return use(x);
}
extern "C" int checked_pair(int x) {
  assert(x > 0 && x < 400);
  return use(x);
}
extern "C" int macro_check(int x) {
  CHECK(x > 0);
  return use(x);
}
extern "C" int literal_check(int x) {
  (static_cast<bool>(x > 0) ? void(0) : failed());
  return use(x);
}
extern "C" int macro_switch(int x) {
  switch (x) {
    CASE(0)
    CASE(1)
    default: __builtin_unreachable();
  }
}
extern "C" int literal_switch(int x) {
  switch (x) {
    case 0: return use(x + 0);
    case 1: return use(x + 1);
    default: __builtin_unreachable();
  }
}
'''

FUNCTIONS = tuple(re.findall(r'extern "C" int (\w+)\(int x\)', SOURCE))
CASES = {"base": [], "track0": ["-ftrack-macro-expansion=0"],
         "ndebug": ["-DNDEBUG"], "opt1": ["-O1"], "no_markers": []}


def nops(listing):
    counts = {}
    active = None
    for row in listing.splitlines():
        start = re.fullmatch(r"\s*[0-9a-f]+ <_?(\w+)>:", row)
        if start:
            active = start[1] if start[1] in FUNCTIONS else None
            if active:
                if active in counts:
                    raise ValueError("duplicate function label")
                counts[active] = 0
        elif active and re.search(r"^\s*[0-9a-f]+:\s+(?:[0-9a-f]{2,8}\s+)+nop\s*$", row):
            counts[active] += 1
    if set(counts) != set(FUNCTIONS):
        raise ValueError("missing function labels in objdump")
    return counts


def run(dest, cxx, objdump):
    dest.mkdir(mode=0o700)
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "HOME": str(dest), "TMPDIR": str(dest),
           "SOURCE_DATE_EPOCH": "1760000000", "CCACHE_DISABLE": "1", "IGCC_DISABLE": "1"}

    def call(*args):
        return subprocess.run(args, env=env, cwd=dest, check=True, stdout=subprocess.PIPE,
                              text=True).stdout

    (dest/"probe.cpp").write_text(SOURCE)
    result = dict(machine=os.uname().machine, version=call(cxx, "-dumpfullversion").strip(),
                  source=sha256(SOURCE.encode()).hexdigest(), trials={})
    for name, extra in CASES.items():
        flags = [cxx, "-std=c++20", "-g0", "-O0", "-fPIC", "-ffunction-sections", *extra]
        preprocess = ["-P"] if name == "no_markers" else []
        call(*flags, *preprocess, "-E", "probe.cpp", "-o", name+".ii")
        rows = result["trials"][name] = {}
        for mode, source in (("direct", "probe.cpp"), ("via", name+".ii")):
            prefix = name+"-"+mode
            call(*flags, "-c", source, "-o", prefix+".o")
            dump = call(objdump, "-d", prefix+".o")
            (dest/(prefix+".asm")).write_text(dump)
            rows[mode] = nops(dump)
    (dest/"summary.json").write_text(json.dumps(result, indent=2)+"\n")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path, help="new private directory")
    parser.add_argument("--cxx", default="/usr/bin/g++-14")
    parser.add_argument("--objdump", default="/usr/bin/objdump")
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.out.resolve(), args.cxx, args.objdump), indent=2))
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(exc, file=sys.stderr)
        sys.exit(1)
