#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure a repeated declaration test, then check decisions, object files and diagnostics."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
import re
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

from make_unit import FIELDS, MODES

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"siblings"))
from creator import Job, compiler, digest, group, prefixes, require, unpack
from driver import ENV, TIMEOUT

REFERENCE = Path("/usr/lib/igcc/toolchains/16/bin/g++")
MARK = re.compile(rb"^igcc-deferred((?: [0-9]+){9})\n", re.M)
ORDER = (("control", "reuse"), ("reuse", "control"), ("reuse", "control"), ("control", "reuse"))
TYPES = b"""template<int N> struct Virtual {
  virtual ~Virtual() = default;
  virtual int number() const { return N; }
};
template<int N> struct Extra {
  virtual ~Extra() = default;
  virtual int plus(int x) { return N + x; }
};
template<int N> struct Final : Virtual<N>, Extra<N> {
  int plus(int x) override { return 2*N+x; }
  int number() const override { return N+1; }
  int compute(int y) { return y+number()+plus(y); }
};
template<int N> int visit(int x) {
  Final<N> item;
  Virtual<N> &v = item;
  Extra<N> &e = item;
  return v.number() + e.plus(x) + item.compute(x);
}
"""
HEAVY = TYPES+b"int compute(int x) { return 0\n"+b"".join(f"+visit<{n}>(x)\n".encode() for n in range(120))+b"; }\n"
EXTRA = {
    "weak": (TYPES+b"template int visit<1>(int);\n", ["-O0", "-fno-weak"]),
    "pic": (TYPES+b"template int visit<2>(int);\n", ["-O2", "-fPIC", "-fvisibility=hidden"]),
    "static": (b"""struct X { X(); explicit X(int); ~X(); int get() const; };
template <int N> struct Thing {
  static inline X shared{N};
  int go() const { static X local{N}; thread_local X x{N}; return shared.get()+x.get()+local.get(); }
};
int f() { return Thing<1>{}.go()+Thing<2>{}.go(); }
""", ["-O0", "-g"]),
    "unused": (b"""inline int never_defined(int);
int caller(int x) { return never_defined(x); }
""", ["-O0"]),
    "clone": (b"""struct A { A() = default; virtual ~A() = default; };
struct B : virtual A { B() = default; ~B() override = default; };
B *f() { return new B(); }
""", ["-O1", "-fno-rtti"]),
    "immediate": (b"""template<int N> struct S {
 static consteval int f(int x) { return N+x; }
 int g(int x) { return f(2)+x; }
};
int test(int x) { return S<3>{}.g(x); }
""", ["-O0"]),
    "inline": (b"""inline __attribute__((always_inline)) int h(int x) { return x+1; }
__attribute__((noinline)) inline int q(int x) { return h(x)*3; }
int f(int x) { return q(x); }
""", ["-O0", "-fkeep-inline-functions"]),
}


def fixtures(folder, archive):
    unpack(folder, archive)
    path = folder/"tables.cpp"
    path.write_bytes(HEAVY)
    yield "vtables", Job(folder, path, folder, ["-std=c++20", "-O0"], 0)
    yield "lexer", group(folder, "lexer")[0][0]
    lua = group(folder, "lua")[0]
    for filename in ("messagemanager.cpp", "settings.cpp"):
        job, = (j for j in lua if j.source.name == filename)
        yield filename, job


def timed(job, tool, syntax):
    cmd = [tool, *job.flags, job.source, *(["-fsyntax-only"] if syntax else ["-c", "-o", "/dev/null"])]
    start = monotonic_ns()
    p = subprocess.run(cmd, cwd=job.cwd, env=ENV, stdin=subprocess.DEVNULL, capture_output=True, timeout=TIMEOUT)
    elapsed = monotonic_ns()-start
    require(not p.stdout and not p.stderr and p.returncode == 0, ("benchmark failed", p.stderr[-300:]))
    return elapsed


def compare(job, tools):
    outputs = {}
    for side, tool in tools.items():
        result = job.direct(tool)
        stderr = result.diagnostics
        if side == "count":
            one, = MARK.findall(stderr)
            observed = dict(zip(FIELDS, map(int, one.split())))
            stderr = MARK.sub(b"", stderr)
            require(observed["disagree"] == 0, "inconsistent predicate")
        require(result.status == 0 and result.obj and result.deps and b".gch" not in result.deps,
                ("compiler error", side, stderr[:350]))
        outputs[side] = dict(obj=digest(result.obj), deps=digest(result.deps), status=result.status,
                             stderr=digest(stderr), size=len(result.obj), diagnostics=len(stderr))
        require(outputs[side] == outputs["control"], ("different compiler output", side))
    return dict(counters=observed, products=outputs)


def display(label, rows):
    delta = median(r["reuse"]/r["control"] for r in rows)-1
    runs = sum(r["reuse"] < r["control"] for r in rows)
    print(label, f"{median(r['control'] for r in rows)/1e6:.2f} ms", f"{100*delta:+.2f}%", runs, "/", len(rows),
          flush=True)


def run(folder, args):
    jobs = dict(fixtures(folder, args.archive))
    tools = {m:args.engines/m/"cxx" for m in MODES}
    tools["exp2"] = REFERENCE
    doc = dict(format=1, jobs=1, source=prefixes.ARCHIVE_SHA,
               compiler={m:compiler(t) for m,t in tools.items()},
               units={m:digest((args.engines/m/"decl2.cc").read_bytes()) for m in MODES},
               harness=digest(Path(__file__).read_bytes()), timing={}, checks={})
    # The two larger Lua files are an independent check of the decision count
    # and generated bytes. Avoid many minutes of object builds to time a tiny predicate.
    plan = [("vtables", False, 8), ("lexer", False, 8), ("messagemanager.cpp", True, 4)]
    for key, syntax, pairs in plan:
        rows = []
        result = doc["timing"][key] = dict(syntax=syntax, rows=rows)
        for side in ORDER[0]:
            timed(jobs[key], tools[side], syntax)
        for i in range(pairs):
            order = ORDER[i%4]
            rows.append(dict(order=order, **{k:timed(jobs[key], tools[k], syntax) for k in order}))
        display(key, rows)
    for name, (body, flags) in EXTRA.items():
        path = folder/(name+".cpp")
        path.write_bytes(body)
        jobs[name] = Job(folder, path, folder, ["-std=c++20", *flags], 0)
    for name, job in jobs.items():
        result = compare(job, tools)
        result["source"] = digest(job.source.read_bytes())
        result["options"] = digest(b"\0".join(s.replace(str(folder), "<ROOT>").encode() for s in job.flags))
        doc["checks"][name] = result
        print(name, list(result["counters"].values()), flush=True)
    return doc


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("engines", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.engines = args.engines.resolve(strict=True)
    args.archive = args.archive.resolve(strict=True)
    require(not args.output.exists(), "existing output")
    with TemporaryDirectory() as tmp:
        data = run(Path(tmp).resolve(), args)
    with args.output.open("xb") as stream:
        stream.write(gzip.compress((json.dumps(data, sort_keys=True, indent=2)+"\n").encode(), mtime=0))
