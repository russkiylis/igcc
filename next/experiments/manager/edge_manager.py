#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure all manager modes on flags that change the work list and secondary outputs."""
from argparse import ArgumentParser
from pathlib import Path
import gzip
import json
from tempfile import TemporaryDirectory

from timing import HERE, SIDES, TOOL, Job, compiler, digest, invoke, require

TEST = b"""template<int N> struct Item {
  virtual int twice(int x) const { return x*2+N; }
  virtual ~Item() {}
};
int run(Item<3> *a, int n) {
  int t = 0;
  for (int i=0; i<n; ++i)
    t += a->twice(i);
  return t;
}
int example(int n) { Item<3> x; return run(&x, n); }
"""
TARGET = b"""__attribute__((target("sse2"))) float f(float a, float b) { return a+b; }
__attribute__((optimize("O2"))) int g(int a, int b) { return a+b; }
float h(int a) { return f(a, 1)+g(a, 2); }
"""
THROW = b"""struct Clean { ~Clean(); };
void go(int n) { Clean c; if (n<0) throw n; }
int test(int n) { try { go(n); return n; } catch(int k) { return k+4; } }
"""
VECTOR = b"""void add(int *__restrict a, int *__restrict b, int n) {
    for (int i=0; i<n; ++i) a[i] += b[i];
}
"""
BASIC = ("-O0","-Og","-O1","-O2","-O3","-Os","-Oz","-Ofast")
EXTRA = {
    "verify":(TEST, ["-O2","-fchecking=1"]),
    "off":(TEST, ["-O2","-fchecking=0"]),
    "devirt":(TEST, ["-O3","-fno-devirtualize","-fno-inline"]),
    "debug":(TEST, ["-Og","-g3","-gdwarf-4"]),
    "ipa":(TEST, ["-O2","-fno-ipa-icf","-fno-ipa-sra"]),
    "target":(TARGET, ["-O0","-falign-functions=32:8:16"]),
    "exception":(THROW, ["-O2","-g","-fPIC"]),
    "disabled":(TEST, ["-O2","-fdisable-tree-ccp1"]),
    "report":(VECTOR, ["-O3","-fopt-info-vec-optimized=report.log"]),
    "dumps":(TEST, ["-O2","-fdump-tree-optimized=tree.log","-fdump-rtl-ira=allocation.log","-fdump-noaddr"]),
    "dead":(b"int f() { int unused; return 0; }\n", ["-O0","-Wall"]),
    "invalid":(b"int f() { return wrong_token; }\n", ["-O2"]),
}
FILES = {"dumps":("tree.log","allocation.log"),"report":("report.log",)}


def cases():
    for level in BASIC:
        yield level[1:], TEST, [level]
    for std in ("98","03","11","14","17","20","23","26"):
        yield "cpp"+std, TEST, ["-O0","-std=c++"+std]
    for k,(body,flags) in EXTRA.items():
        yield k,body,flags


def exercise(job, name, tool):
    products, reports = {}, {}
    for mode in (*SIDES, "count", "exp2"):
        result, counts = invoke(job, tool if mode!="exp2" else TOOL, mode if mode!="exp2" else "normal", False)
        if mode == "count":
            observed = counts
        require(result.status == int(name=="invalid") and bool(result.obj) == (name!="invalid"),
                ("compile error", name, mode, result.diagnostics[:350]))
        detail = {}
        for k in FILES.get(name,()):
            path = job.cwd/k
            require(path.is_file() and path.stat().st_size>0, ("empty dump", name,k))
            detail[k] = digest(path.read_bytes())
            path.unlink()
        reports[mode]=detail
        products[mode]=result.signatures()
        require(products[mode] == products["normal"] and detail == reports["normal"],
                ("output changed",name,mode,{k for k,v in detail.items() if v!=reports["normal"].get(k)},
                 {k for k,v in products[mode].items() if v!=products["normal"].get(k)}))
    return dict(outputs=products, reports=reports, counters=observed)


def measure(root,tool):
    data = dict(format=1, script=digest(Path(__file__).read_bytes()), compiler=compiler(tool),
                release=compiler(TOOL), tests={})
    path = root/"candidate.cpp"
    for name, body, flags in cases():
        job = Job(root,path,root,flags,0)
        job.write(body)
        mode = exercise(job,name,tool)
        data["tests"][name]=dict(**mode,source=digest(body),options=flags)
        print(name,list(mode["counters"].values()),flush=True)
    return data


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("tool",type=Path)
    cli.add_argument("output",type=Path)
    args=cli.parse_args()
    require(not args.output.exists(),"existing result")
    with TemporaryDirectory() as tmp:
        doc = measure(Path(tmp).resolve(),args.tool.resolve())
    with args.output.open("xb") as fd:
        fd.write(gzip.compress((json.dumps(doc,sort_keys=True,separators=(",",":"))+"\n").encode(),mtime=0))
