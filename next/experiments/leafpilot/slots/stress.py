#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise repeated GCC collections with synthetic C++, without PCH or plugins."""
from argparse import ArgumentParser
from contextlib import chdir
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from stage import ENV, digest, need

BODY = """template<int N> struct Holder {
  struct alignas(32) Payload { long value[6]; };
  Payload data;
  int get() const noexcept { return int(data.value[N % 6]) + N; }
  virtual int visit(int x) const { return get() + x; }
  virtual ~Holder() = default;
};
template<int N> struct Child : Holder<N> {
  int visit(int x) const override { return Holder<N>::visit(x) - 1; }
};
template<int N> int run(int x) {
  Child<N> child{};
  auto f = [&child] (int y) { return child.visit(y); };
  try { if (x < 0) throw x; return f(x); }
  catch (int e) { return f(-e); }
}
""" + "".join(f"int helper{i}(int x) {{ return run<{i}>(x); }}\n" for i in range(32))
FLAGS = ("-nostdinc", "-std=gnu++20", "-frandom-seed=pilot", "-fdiagnostics-color=never",
         "--param=ggc-min-expand=10", "--param=ggc-min-heapsize=256")
CASES = (("-O0", "-g"), ("-O2",), ("-O2", "-g3", "-gdwarf-5"),
         ("-O0", "-gdwarf-4", "-g", "-fchecking=2"), ("-O2", "-fsanitize=undefined"))


def compile_one(image, flags, *, trace=False):
    paths = (Path("unit.s"), Path("unit.d"))
    for path in paths:
        path.unlink(missing_ok=True)
    cmd = [image, "-fmem-report" if trace else "-quiet", *FLAGS, *flags,
           "unit.cc", "-MD", "unit.d", "-MT", "unit.o", "-o", "unit.s"]
    p = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=180,
                       env=dict(ENV, TMPDIR=str(Path.cwd())))
    need(not p.returncode and not p.stdout, "failed stress compilation")
    data = {path.name: digest(path) for path in paths}
    if trace:
        events = re.findall(rb"\{GC [0-9][^}]* -> [^}]+\}", p.stderr)
        start = p.stderr.find(b"Memory still allocated at the end of the compilation process")
        end = p.stderr.find(b"\nTotal ", start)
        need(start >= 0 and end > start and len(events) >= 2, "missing collection evidence")
        data.update(collections=len(events), heap_rows=sha256(p.stderr[start:end]).hexdigest())
    else:
        need(not p.stderr, "unexpected compiler diagnostics")
    return data


def test(images):
    signatures = [digest(image) for image in images]
    need(len(set(signatures)) == 2, "two different images required")
    Path("unit.cc").write_text(BODY)
    cases = []
    for flags in CASES:
        base, trial = (compile_one(image, flags) for image in images)
        need(base == trial, "different assembly or dependencies")
        cases.append(dict(flags=flags, **base))
    # GCC records -fmem-report in DW_AT_producer. Compare assembly with
    # identical flags and dependency files across both kinds of invocation.
    # The timing and collection log can vary on repeated control runs.
    traced = [compile_one(image, CASES[0], trace=True) for image in images]
    for row in traced:
        need(row["unit.s"] == traced[0]["unit.s"] and row["unit.d"] == cases[0]["unit.d"],
             "different assembly or dependencies while tracing")
    need(signatures == [digest(image) for image in images], "compiler changed")
    return dict(schema=1, images=signatures, source=digest(Path("unit.cc")), flags=FLAGS,
                cases=cases, traces=traced)


def main(a):
    os.umask(0o077)
    images = [p.resolve(strict=True) for p in (a.base, a.trial)]
    need(not a.report.exists(), "choose a new report path")
    with TemporaryDirectory(dir=a.report.parent) as tmp, chdir(tmp):
        report = test(images)
    with a.report.open("x") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")
    traces = report["traces"]
    print(json.dumps(dict(matched=len(CASES), collections=[r["collections"] for r in traces],
                          same_heap_rows=traces[0]["heap_rows"] == traces[1]["heap_rows"])))


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    for arg in ("base", "trial", "report"):
        cli.add_argument(arg, type=Path)
    main(cli.parse_args())
