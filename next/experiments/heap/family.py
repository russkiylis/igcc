#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Replay two collection schedules on complete Qt Creator Lua translation units."""
from concurrent.futures import ThreadPoolExecutor
from time import monotonic_ns

import pressure as p
from creator import group, prepare
from pressure import ArgumentParser, Path, TemporaryDirectory, compiler, digest, gzip, json, median, replace, require

TOOLS=("base","grow140")
CASES=("action","core","fetch","gui","hook","install","macro","messagemanager","qt",
       "qtcprocess","settings","texteditor","translate","utils")


def speed(jobs,engine,policy,workers):
    def run(item):
        name,job=item
        return name,p.measure(job,engine,policy)
    start=monotonic_ns()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results=dict(pool.map(run,jobs.items()))
    return dict(elapsed=monotonic_ns()-start,results=results)


def summarize(doc):
    def ratio(n):
        return median(row["grow140"]["results"][n]["wall"]/row["base"]["results"][n]["wall"] for row in doc["runs"])
    for k in doc["names"]:
        rss=[max(row[pol]["results"][k]["rss"] for row in doc["runs"])/1024 for pol in TOOLS]
        counts=[doc["probe"][pol][k]["collections"] for pol in TOOLS]
        print(k,f"{ratio(k)-1:+.2%}",*[round(n) for n in rss],"MiB",counts,flush=True)
    for pol in TOOLS:
        pairs=[(row[pol]["elapsed"]/1e9,sum(r["cpu"] for r in row[pol]["results"].values())/1e9)
               for row in doc["runs"]]
        print(pol,"wall and CPU",*[round(median(values),3) for values in zip(*pairs)],flush=True)


def test(root,args):
    engine=args.engine.resolve(strict=True)
    plugin=p.build(root)
    # Each worker writes its own files. Both use the same source tree,
    # generated moc include, target names and working directory.
    from creator import unpack
    unpack(root,args.archive)
    jobs,info=group(root,"lua")
    require(tuple(job.source.stem for job in jobs)==CASES,"wrong source group")
    selected={}
    for key in args.cases:
        original,=(j for j in jobs if j.source.stem==key)
        out=root/key
        out.mkdir()
        selected[key]=replace(original,out=out)
    moc=prepare(selected.values())
    doc=dict(format=1,names=list(selected),archive=p.prefixes.ARCHIVE_SHA,script=digest(Path(__file__).read_bytes()),
             helper=digest((p.HERE/"pressure.py").read_bytes()),compiler=compiler(engine),reference=compiler(p.TOOL),
             source=info,defaults=p.defaults(engine),workers=args.jobs,products={},runs=[],probe={},moc=moc)
    for i in range(args.rounds):
        order=p.order(TOOLS,i)
        current=dict(order=order)
        for policy in order:
            record=speed(selected,engine,policy,args.jobs)
            current[policy]=record
            print("round",i+1,policy,round(record["elapsed"]/1e9,3),"s",
                  [(k,x["rss"]//1024) for k,x in record["results"].items()],flush=True)
        doc["runs"].append(current)
    for k,job in selected.items():
        doc["products"][k]=job.direct(p.TOOL).success().signatures()
    for policy in TOOLS:
        doc["probe"][policy]={k:p.measure(job,engine,policy,plugin) for k,job in selected.items()}
        for name,expected in doc["products"].items():
            require(all(row[policy]["results"][name]["product"]==expected for row in doc["runs"])
                    and doc["probe"][policy][name]["product"]==expected,("compiler mismatch",name,policy))
    return doc


if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    for key in ("archive","engine","out"):
        parser.add_argument(key,type=Path)
    parser.add_argument("--cases",required=True,nargs="+",choices=CASES)
    parser.add_argument("--rounds",type=int,default=2,choices=(2,4,6))
    parser.add_argument("--jobs",type=int,default=1,choices=(1,2))
    args=parser.parse_args()
    require(not args.out.exists() and len(args.cases)==len(set(args.cases))>=args.jobs,"invalid request")
    with TemporaryDirectory() as tmp:
        report=test(Path(tmp).resolve(),args)
    summarize(report)
    with args.out.open("xb") as out:
        out.write(gzip.compress((json.dumps(report,sort_keys=True,separators=(",",":"))+"\n").encode(),mtime=0))
