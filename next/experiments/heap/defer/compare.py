#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare two matched GCC images on complete Qt Creator Lua C++ compilations."""
from argparse import ArgumentParser
from dataclasses import replace
import json
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
# Load this generator by path. The kit verifier uses a different generate.py.
spec = spec_from_file_location("memory_source", HERE/"generate.py")
generate = module_from_spec(spec)
spec.loader.exec_module(generate)
sys.path.insert(0, str(HERE.parent))
from headroom import f, numbers, p, require, unpack
from capacity import instrument
from check_headroom import DISCOVERY, HELD_OUT

MODES = ("base","trial")


def validate_build(work, directory, mode):
    source = work/"src-igcc"
    for key, text in generate.render(source,mode).items():
        require((directory/(key+".cc")).read_text() == text, "unexpected source")
    require((directory/"mode").read_text().strip() == mode, "wrong build variant")
    require(p.digest((directory/"cp-gimplify.cc").read_bytes().split(b"\n",1)[1]) ==
            "2483386d6d2e66f2c68d00d5cb35ba647b49af8e4551e18c0e22d2aad0f0a1ef", "fold source")
    proc = p.run(["sha256sum","--quiet","-c","binary.sha256"],directory)
    require(not proc.returncode and not proc.stdout and not proc.stderr, "bad compiler checksum")
    engine = directory/"cxx"
    check = p.run([engine,"-print-prog-name=cc1plus"], directory)
    image = directory/"cc1plus"
    require(not check.returncode and not check.stderr and check.stdout.strip()==bytes(image),
            "wrong frontend")
    return engine,p.digest(image.read_bytes())


def report_gc(job, engine, expected, flags=()):
    # A separate compiler run. Only the ordinary GCC timing report is requested.
    task = replace(job,flags=[*job.flags,*flags,"-ftime-report"])
    task.reset()
    run = p.run(task.command(engine), task.cwd)
    require(not run.stdout and run.returncode == 0 and b"TOTAL" in run.stderr
            and not re.search(rb"(?:warning|error|note):", run.stderr), "GCC time report")
    require(task.result(0,b"",1).success().signatures()==expected, "report changed product")
    return gc_report_ms(run.stderr)


def gc_report_ms(report):
    # GCC 16.2 has just one time column (wall), then a byte count.
    # A row below the display threshold may disappear. This is not a sweep count.
    lines = [line.strip() for line in report.splitlines()]
    headers = [line.split() for line in lines if line.startswith(b"Time variable")]
    require(headers == [[b"Time", b"variable", b"wall", b"GGC"]]
            and sum(line.startswith(b"TOTAL ") for line in lines) == 1, "report layout")
    values = [line for line in lines if b"garbage collection" in line]
    if not values:
        return 0
    require(len(values) == 1, "ambiguous report")
    match = re.match(rb"garbage collection\s*:\s*(\d+)[.](\d\d)\s+\(\s*\d+%\)", values[0])
    require(match is not None, "invalid time")
    return int(match[1])*1000 + int(match[2])*10


def select(a):
    engines, signatures = {}, {}
    for mode in MODES:
        engines[mode], signatures[mode] = validate_build(a.work, getattr(a,mode), mode)
    require(signatures["base"] != signatures["trial"], "identical frontends")
    if not a.tuned:
        return engines, signatures
    sys.path.insert(0,str(HERE.parents[1]/"leafpilot"))
    from stage import DRIVER, EXP2, digest, query, variant_of, verify
    kit = a.tuned.resolve(strict=True)
    drivers, metadata = verify(kit)
    require(variant_of(metadata) == "defer", "wrong recipe")
    installed = Path(query(DRIVER,"-print-prog-name=cc1plus")).resolve(strict=True)
    require(DRIVER == p.TOOL and digest(DRIVER) == EXP2["cxx"]
            and digest(installed, elf=True) == EXP2["cc1plus"], "unexpected control")
    drivers["base"] = DRIVER
    active = dict(base=EXP2,leaf=metadata["leaf"])
    for side, mode in zip(("base","leaf"),MODES,strict=True):
        require(metadata[side].get("pre_bolt") == signatures[mode]
                and metadata[side]["training"] == "per-image", "unexpected BOLT input")
        engines[mode], signatures[mode] = drivers[side], active[side]["cc1plus"]
    return engines, signatures


def run(a, root):
    engines, signatures = select(a)
    defaults = p.defaults(engines["base"])
    require(defaults == p.defaults(engines["trial"]) and defaults["expand"] == 100
            and defaults["heapsize"] in (262144,327680),"different initial options")
    unpack(root, a.archive)
    jobs,_ = f.group(root,"lua")
    require(tuple(j.source.stem for j in jobs) == f.CASES, "unexpected files")
    selected = {}
    for name in a.cases:
        job, = (j for j in jobs if j.source.stem == name)
        (root/name).mkdir()
        selected[name] = replace(job,out=root/name)
    f.prepare(selected.values())
    expected, samples = {}, []
    p.POLICIES.update({k:() for k in MODES})
    for i in range(a.rounds):
        for mode in p.order(MODES,i):
            m = f.speed(selected, engines[mode], mode, a.jobs)
            rows = []
            for k in a.cases:
                result = m["results"][k]
                require(expected.setdefault(k,result["product"]) == result["product"],
                        "different output")
                rows.append(numbers(result))
            samples.append(dict(policy=mode,total_ns=m["elapsed"],rows=rows))
            print(i+1,mode,"wall",round(m["elapsed"]/1e9,3),
                  "CPU",round(sum(r[1] for r in rows)/1e9,3),
                  "peak MiB",max(r[2] for r in rows)//1024,flush=True)
    gc, observation = {}, {}
    if a.capacity:
        for mode in MODES:
            observation[mode] = instrument(selected,engines[mode],mode,a.jobs,expected)
        print("anonymous KiB",observation,flush=True)
    if a.gc:
        job = selected[a.gc]
        force = ["--param=ggc-min-heapsize="+str(defaults["heapsize"])]
        for mode in MODES:
            gc[mode] = [report_gc(job,engines[mode],expected[a.gc],flags)
                        for flags in ([],force)]
            print("GC", mode, "normal, explicit ms", *gc[mode], flush=True)
    if a.stock:
        for name,job in selected.items():
            require(job.direct(p.TOOL).success().signatures()==expected[name],"stock mismatch")
        print("identical to installed",len(selected),flush=True)
    require(select(a) == (engines, signatures), "frontend changed")
    return dict(format=1,names=a.cases,defaults=defaults,images=signatures,jobs=a.jobs,
                results=samples,sampled=observation,gc=gc,observed=a.gc,stock=a.stock or bool(a.tuned))


def main():
    cli = ArgumentParser(description=__doc__)
    for key in ("work","archive","base","trial","out"):
        cli.add_argument(key,type=Path)
    cli.add_argument("--cases",nargs="+",choices=f.CASES,default=DISCOVERY+HELD_OUT)
    cli.add_argument("--jobs",type=int,choices=(1,2,4,6,12),default=4)
    cli.add_argument("--rounds",type=int,choices=(2,4),default=2)
    cli.add_argument("--gc",choices=f.CASES)
    cli.add_argument("--tuned",type=Path,help="compare installed exp2 and this per-image BOLT kit")
    cli.add_argument("--stock",action="store_true")
    cli.add_argument("--capacity",action="store_true")
    a = cli.parse_args()
    require(not (a.tuned and a.stock), "installed compiler already selected")
    require(a.jobs <= len(set(a.cases)) == len(a.cases) and (not a.gc or a.gc in a.cases)
            and not a.out.exists() and not a.out.is_symlink(), "invalid plan")
    with TemporaryDirectory(dir=a.out.parent) as path:
        document = run(a, Path(path).resolve())
    with a.out.open("x") as target:
        json.dump(document,target,sort_keys=True,separators=(",",":"))
        target.write("\n")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        tb, locations = exc.__traceback__, []
        while tb:
            file = Path(tb.tb_frame.f_code.co_filename).stem
            if file in ("compare","capacity","generate","family","creator","pressure","driver","observe"):
                locations.append(f"{file}@{tb.tb_lineno}")
            tb = tb.tb_next
        print(type(exc).__name__, *locations, file=sys.stderr)
        sys.exit(2)
