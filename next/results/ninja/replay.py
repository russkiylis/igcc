#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Replay six builds from the Qt timings. Export no paths, command keys or mtimes."""
from argparse import ArgumentParser
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]/"tools"))
import ninja_time as nt

SAVED=HERE/"outside_objects.json.gz"
OUTPUT=HERE/"totals.json"
CPUS=("ryzen","intel")
TOOLS=("gcc","igcc","clang")


def collect(host,logs=None):
    base=HERE.parent/"qt6"/host
    times=json.loads(gzip.decompress((base/"intervals.json.gz").read_bytes()))
    items={}
    if not logs:
        saved=json.loads(gzip.decompress(SAVED.read_bytes()))
        nt.need(set(saved)==set(CPUS) and set(saved[host])==set(TOOLS),"host set")
    for key in TOOLS:
        label="real-"+key
        meta=json.loads((base/(label+"-summary.json")).read_bytes())
        obj=sorted(times[key].values())
        nt.need(len(obj)==meta["timing"]["object_count"] and
                sum(b-a for a,b in obj)==sum(meta["timing"]["sum_object_ms"].values()),"object records")
        digest=meta["logs"][".ninja_log"]
        if logs:
            log=nt.snapshot(logs/(label+".ninja_log"))
            nt.need(sha256(log).hexdigest()==digest,"different Ninja log")
            edges=nt.edges(log)
            nt.need(sorted([a,b] for a,b,k in edges if k=="object")==obj,"object intervals")
            items[key]=dict(source=digest,archive=[[a,b] for a,b,k in edges if k=="archive"],
                            other=[[a,b] for a,b,k in edges if k=="other"])
        else:
            data=saved[host][key]
            nt.need(set(data)=={"source","archive","other"} and data["source"]==digest,
                    "unexpected fields or input")
            edges=[(a,b,k) for k,records in (("object",obj),("archive",data["archive"]),
                                              ("other",data["other"])) for a,b in records]
            d=nt.measure(edges)
            nt.need(d["peak"]==meta["jobs"] and d["window_ms"]==meta["timing"]["last_edge_ms"]
                    and len(data["archive"])==(59 if host=="ryzen" else 2),"target or concurrency")
            items[key]=d
    return items


def main():
    cli=ArgumentParser(description=__doc__)
    for host in CPUS:
        cli.add_argument("--"+host,type=Path,help="directory with the original three logs")
    cli.add_argument("--save",action="store_true")
    args=cli.parse_args()
    if args.ryzen or args.intel or args.save:
        nt.need(args.ryzen and args.intel,"supply both original sets")
        raw={h:collect(h,getattr(args,h)) for h in CPUS}
        if args.save:
            with SAVED.open("xb") as f:
                f.write(gzip.compress(json.dumps(raw,sort_keys=True,separators=(",",":")).encode(),mtime=0))
        nt.need(raw==json.loads(gzip.decompress(SAVED.read_bytes())),"different intervals")
    fresh={h:collect(h) for h in CPUS}
    report=dict(format=1,summary=fresh,intervals=sha256(gzip.decompress(SAVED.read_bytes())).hexdigest(),
                tool=sha256(Path(nt.__file__).read_bytes()).hexdigest())
    if args.save:
        with OUTPUT.open("x") as f:
            f.write(json.dumps(report,indent=2,sort_keys=True)+"\n")
    nt.need(json.loads(OUTPUT.read_bytes())==report,"clock calculation changed")
    for name,d in fresh.items():
        for key,row in d.items():
            ar=row["kinds"]["archive"]
            print(name,key,"total",row["window_ms"],"archive active",ar["active_ms"],
                  "archive alone",ar["alone_ms"],"ms")


if __name__=="__main__":
    main()
