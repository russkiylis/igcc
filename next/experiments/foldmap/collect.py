#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Make GCC discard deletable roots between unrelated C++ declarations."""
from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory

from time_foldmap import SPEC
from trials import TOOL, Job, compiler, digest, invoke, require, save


def stress():
    # cp/semantics.cc can collect at the end of a template definition.
    unit=b"".join(f"""
constexpr int c{i}(int a) {{ return a + {i}; }}
int f{i}(int x) {{ return c{i}(x&7) + c{i}(5); }}
template<int J> constexpr int t{i}(int x) {{ return c{i}(x) + J; }}
int g{i}(int x) {{ return t{i}<{i}>(x); }}
static_assert(t{i}<1>(4)=={i+5});
""".encode() for i in range(18))
    common=["-std=c++20","-fchecking=1","-fdiagnostics-color=never"]
    return unit,{name:common+opts+extra for name,opts,extra in (
        ("base",["-O0","-g0"],[]),
        ("early",["-O0","-g0"],["--param=ggc-min-expand=0","--param=ggc-min-heapsize=0"]),
        ("debug",["-Og","-g"],["--param=ggc-min-expand=0","--param=ggc-min-heapsize=0"]))}


def run(folder,driver):
    data,inputs=stress()
    doc=dict(format=1,compiler=compiler(driver),reference=compiler(TOOL),source=digest(data),
             inputs=SPEC.identities(),cases={})
    for key,flags in inputs.items():
        job=Job(folder,folder/"repeat.C",folder,flags,0)
        job.write(data)
        row=doc["cases"][key]=dict(flags=flags,products={})
        for side in ("exp2",*SPEC.sides,"count"):
            result,c=invoke(SPEC,job,driver,side)
            result.success()
            require(not result.diagnostics,"unexpected compiler messages")
            if side=="exp2":
                control=result
            else:
                control.check(result)
            row["products"][side]=result.signatures()
        row["counters"]=c
        print(key,"created",c["created"],"cleared",c["cleared"],"hits",c["hits"],flush=True)
    return doc


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("driver",type=Path)
    p.add_argument("output",type=Path)
    opt=p.parse_args()
    with TemporaryDirectory() as folder:
        report=run(Path(folder).resolve(),opt.driver.resolve())
    save(opt.output,report)
