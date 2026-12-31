#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Time fixed Qt Creator workloads with separate images or a single controlled image."""
from argparse import ArgumentParser
from pathlib import Path
from platform import machine, system
import json
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"parmtail"))
from paired import Workload, cc, run as switched_run, schedule, summarize

MANIFEST = json.loads((HERE/"manifest.json").read_bytes())
LEGACY = tuple(cc.QT)
HEAVY = ("node","values","children","events","preview","information")
CASES = dict(zip(LEGACY + HEAVY, [*MANIFEST["legacy"], *MANIFEST["heavy"]], strict=True))
GROUPS = {"legacy": LEGACY, "heavy": HEAVY, "all": LEGACY + HEAVY}


def digest(value):
    return isinstance(value,str) and re.fullmatch("[a-f0-9]{64}",value) is not None


def verify(data):
    names = GROUPS[data["group"]]
    if type(data["seed"]) is not int or type(data["negative"]) is not bool:
        raise ValueError("configuration")
    if data["cmake"] != MANIFEST["cmake"] or data["inputs"] != {n:MANIFEST["hashes"][CASES[n]] for n in names}:
        raise ValueError("input identities")
    if len(data["images"]) != 2 or not all(map(digest,data["images"])):
        raise ValueError("compiler identities")
    if bool(data["switch"] or data["negative"]) != (data["images"][0]==data["images"][1]):
        raise ValueError("comparison type")
    if set(data["products"]) != set(names):
        raise ValueError("missing products")
    for p in data["products"].values():
        if len(p) != 3 or not all(map(digest,p)):
            raise ValueError("product digests")
    blocks = data["blocks"]
    expected = list(schedule(names,data["rounds"],data["seed"]))
    if len(expected) != len(blocks):
        raise ValueError("block count")
    for row, item in zip(blocks,expected):
        if item != (row["id"],row["case"],tuple(row["order"])):
            raise ValueError("block order")
        if len(row["times"])!=4 or any(len(t)!=2 or any(type(n) is not int or n<=0 for n in t)
                                       for t in row["times"]):
            raise ValueError("invalid timing")
    stats = {n:summarize(data,(n,)) for n in names}
    for group, subset in GROUPS.items():
        if set(subset).issubset(names):
            stats[group] = summarize(data,subset)
    if "node" in names:
        stats["heavy_without_node"] = summarize(data,HEAVY[1:])
    return stats


def show(data):
    print("A/A" if data["negative"] else "A/B", data["switch"] or "separate", "seed",data["seed"])
    for name, stats in verify(data).items():
        for kind, r in stats.items():
            print(f"{name:20} {kind:4} {r['median_ratio']:.6f} {r['wins']}/{r['pairs']} "
                  f"AB={r['ab']:.6f} BA={r['ba']:.6f} block={r['median_block_ratio']:.6f} "
                  f"range=[{r['block_min']:.6f},{r['block_max']:.6f}] base={r['baseline_ms']:.2f}ms")


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("image",type=Path,help="control or single test cc1plus")
    cli.add_argument("work",type=Path,help="fresh scratch directory")
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--trial",type=Path,help="second, independently linked cc1plus")
    mode.add_argument("--switch",help="one-image selector slug, e.g. parmtail or earlytypes")
    cli.add_argument("--negative",action="store_true",help="both sides run the control")
    cli.add_argument("--source",type=Path,required=True,help="pinned QmlPuppetCommunication tree")
    cli.add_argument("--sysroot",type=Path,default=Path("/"))
    cli.add_argument("--private",type=Path)
    cli.add_argument("--group",choices=GROUPS,default="heavy")
    cli.add_argument("--rounds",type=int,default=8)
    cli.add_argument("--seed",type=int,default=162053)
    args = cli.parse_args()
    if not args.trial and not args.switch and not args.negative:
        cli.error("select --switch, --trial or --negative")
    if args.switch and not re.fullmatch("[a-z][a-z0-9_]{0,40}",args.switch):
        cli.error("invalid selector")
    a = args.image.resolve(strict=True)
    b = args.trial.resolve(strict=True) if args.trial else a
    hashes = [cc.digest(p) for p in (a,b)]
    if (hashes[0]==hashes[1]) != bool(args.switch or args.negative):
        cli.error("use distinct images for an ordinary trial and identical images for a negative control")
    src,work = args.source.resolve(strict=True),args.work.resolve()
    if work.is_relative_to(src) or cc.digest(src/"QmlPuppetCommunication.cmake") != MANIFEST["cmake"]:
        cli.error("need an unchanged input tree and a separate work directory")
    names = GROUPS[args.group]
    paths = {n:src/CASES[n] for n in names}
    plan = list(schedule(names,args.rounds,args.seed))
    opts = cc.options(args.sysroot.resolve(),src,args.private.resolve() if args.private else None)
    if args.switch:
        suite = Workload(args.switch,"IGCC_TEST_"+args.switch.upper(),f"igcc-{args.switch}-mode=".encode(),
                         (),(),lambda name:"",())
    data = dict(cmake=MANIFEST["cmake"], images=hashes, host=[system(),machine()],group=args.group,
                inputs={n:cc.digest(p) for n,p in paths.items()}, products={}, blocks=[],
                switch=args.switch,negative=args.negative,rounds=args.rounds,seed=args.seed)
    if data["inputs"] != {n:MANIFEST["hashes"][CASES[n]] for n in names}:
        cli.error("source changed")
    work.mkdir(mode=0o700)
    (work/"tmp").mkdir(mode=0o700)

    def measure(name,side):
        if args.switch:
            times,product = switched_run(a,paths[name],opts,work,side,args.negative,suite)
        else:
            times,raw = cc.compile_one((a,b)[side],paths[name],opts,work,True)
            product = raw[1:]
        if data["products"].setdefault(name,product) != product:
            raise ValueError(f"different assembly, dependencies or diagnostic output on {name}")
        return times

    for name in names:
        for side in (0,1):
            measure(name,side)
    for block, name, order in plan:
        row = [measure(name,side) for side in order]
        data["blocks"].append(dict(id=block,case=name,order=order,times=row))
    if hashes != [cc.digest(p) for p in (a,b)] or data["inputs"] != {n:cc.digest(p) for n,p in paths.items()}:
        raise ValueError("compiler or input changed")
    show(data)
    with (work/"report.json").open("x") as out:
        json.dump(data,out,indent=2)
        out.write("\n")


if __name__=="__main__":
    main()
