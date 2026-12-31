#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only fan-out analysis of a verified historical Qt trace. No object can be restored."""
from argparse import ArgumentParser
from collections import Counter
import gzip
import json
from pathlib import Path
from statistics import median
import stat
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"featureparallel"))
from jobs import Slots,canonical,digest,m,need,read

PARENT = HERE.parent/"featuredates/mac.json.gz"
COUNTERS = HERE.parent/"featurebatch/mac.json"
TYPES = ("source","header","negative")


def affected(paths,commands):
    """One bit per invocation. Keep exact bytes, including spellings of missing searches."""
    mask = {}
    for bit,command in enumerate(commands):
        need(paths[command],"missing command evidence")
        for name in paths[command]:
            need(type(name) is bytes and name.startswith(b"/") and b"\0" not in name,
                 "invalid absolute name")
            mask[name] = mask.get(name,0)|(1<<bit)
    return mask


def remaining(owners,candidates,changes,*,complete=False):
    """Only subtract from independently proven candidates. Never infer additional hits."""
    if complete is not True:
        return 0
    denied = 0
    for path in changes:
        mask = owners.get(path)
        if type(mask) is not int or mask<=0:
            return 0
        denied |= mask
    return candidates & ~denied


def distribution(candidates,groups):
    """Anonymous frequency table of (all observers, candidates invalidated, cases)."""
    counts = Counter((bits.bit_count(),(bits&candidates).bit_count()) for bits in groups)
    return [[degree,lost,n] for (degree,lost),n in sorted(counts.items())]


def summaries(table,size):
    retained = [size-lost for _,lost,n in table for _ in range(n)]
    need(retained,"empty population")
    return dict(cases=len(retained),min=min(retained),median=median(retained),max=max(retained),
                no_loss=retained.count(size),all_lost=retained.count(0),retained_sum=sum(retained))


def reference():
    raw = read(PARENT)[0]
    data = json.loads(gzip.decompress(raw))
    m.validate_dates(data)
    names = sorted(m.clean(data))
    candidates = sum(1<<i for i,n in enumerate(names) if data["rows"][n]["decision"]=="candidate")
    return raw,data,names,candidates


def analyze(root):
    raw,data,commands,candidates = reference()
    need(read(root/"report.json.gz")[0]==raw,"different parent")
    store = Slots(root/"slots")
    state = store.load()
    need(state["context"]==data["context"] and
         set(state["lookup"])==set(state["context"]["actions"].values()),"generation drift")
    selected = root/"qt6/QtCore/qtcore-config.h"
    checks = m.shared._Batch(selected,Counter())
    files,primary = {},{}
    query_counts = Counter()
    for name in commands:
        k = state["context"]["actions"][name]
        meta_raw = m.slots.owned(m.slots.shard(store.before,k),64<<20)
        meta = json.loads(meta_raw)
        need(state["lookup"][k]==digest(meta_raw) and canonical(meta)==meta_raw
             and meta["command"]==k and meta["old"] is True and meta["format"]==1,
             "unbound command record")
        parts = {role:store.get(value) for role,value in meta["parts"].items()}
        dep = parts["dep"]
        origin = tuple(meta["origin"])
        row = data["rows"][name]
        need(digest(parts["selected"])==m.slots.BEFORE and
             digest(parts["product"])==row["initial"]["output"] and
             digest(dep)==row["initial"]["deps"],"different seed product")
        proof = m.slots.proof(parts["selected"],origin,parts)
        need(proof["rule"]==row["decision"] and all(meta[k]==v for k,v in proof.items()),
             "different evidence")
        names = tuple(m.direct.queries(parts["search"]))
        actual,stamp,target = checks.inspect(m.shared.Request(names,dep))
        need(digest(actual)==m.AFTER and origin==target and stamp==meta["stamp"],
             "live inputs differ from the archived trace")
        # Preserve spellings. Even Path("./a") would change a query.
        deps = dep[8:-1].replace(b"\\\n",b" ").split()
        need(deps[0].rsplit(b"/",1)[-1]==name.encode() and bytes(selected) in deps,"different source")
        files[name] = {q[1:] for q in names}|set(deps)
        primary[name] = deps[0]
        query_counts.update(q[:1].decode() for q in names)
    owners = affected(files,commands)
    need(set(owners)==set(checks.paths),"unobserved indexed path")
    # Positive content mutations affect every recorded spelling of the
    # same physical file. A negative result is a single logical probe only.
    by_file = {}
    physical = {}
    negatives = []
    directories = 0
    for path,mask in owners.items():
        st = checks.paths[path]
        if type(st) is int:
            negatives.append(mask)
        elif stat.S_ISDIR(st.st_mode):
            directories += 1
        else:
            need(stat.S_ISREG(st.st_mode),"unsupported input")
            key = st.st_dev,st.st_ino
            physical[path] = key
            by_file[key] = by_file.get(key,0)|mask
    full = (1<<len(commands))-1
    need(by_file[checks.target]==full and query_counts["i"]==directories*len(commands) and
         all(owners[p]==full for p,st in checks.paths.items() if type(st) is not int
             and stat.S_ISDIR(st.st_mode)),"incomplete common evidence")
    sources = {physical[n] for n in primary.values()}
    need(len(sources)==len(commands) and checks.target not in sources,"ambiguous primary")
    categories = dict(source=[by_file[k] for k in sources],
                      header=[mask for k,mask in by_file.items() if k not in sources and k!=checks.target],
                      negative=negatives)
    # Check fast invalidation against an independent scan of raw per-command
    # references for every individual path before reporting projections.
    for name in owners:
        slow = sum(1<<i for i,cmd in enumerate(commands) if name not in files[cmd])
        need(remaining(owners,candidates,[name],complete=True)==(candidates&slow),"impact mismatch")
    tables = {key:distribution(candidates,groups) for key,groups in categories.items()}
    return dict(format=1,parent=digest(raw),clean=len(commands),candidates=candidates.bit_count(),
                verified=len(files),paths=len(owners),distinct_masks=len(set(owners.values())),
                references=sum(map(len,files.values())),directories=directories,physical=len(by_file),
                queries=dict(query_counts),tables=tables,
                summary={k:summaries(v,candidates.bit_count()) for k,v in tables.items()})


def validate(report):
    raw,_,commands,candidates = reference()
    count,slots = len(commands),candidates.bit_count()
    keys = {"format","parent","clean","candidates","verified","paths","distinct_masks",
            "references","directories","physical","queries","tables","summary"}
    numeric = keys-{"parent","tables","queries","summary"}
    need(set(report)==keys and all(type(report[k]) is int and 0<report[k]<=10**7 for k in numeric)
         and report["format"]==1 and report["parent"]==digest(raw)
         and count==report["clean"]==report["verified"] and report["candidates"]==slots,"wrong parent")
    tables = report["tables"]
    need(set(tables)==set(report["summary"])==set(TYPES),"wrong classes")
    for k,rows in tables.items():
        need(rows and sorted(rows)==rows and len({(r[0],r[1]) for r in rows})==len(rows) and
             all(all(type(v) is int for v in row) and 1<=row[0]<=count and
                 max(0,row[0]-(count-slots))<=row[1]<=min(row[0],slots) and 0<row[2]<=report["paths"]
                 for row in rows),"inconsistent fan-out")
        need(summaries(rows,slots)==report["summary"][k],"bad summary")
    n = {k:report["summary"][k]["cases"] for k in TYPES}
    need(n["source"]==count and n["source"]+n["header"]+1==report["physical"] and
         n["negative"]+report["directories"]+report["physical"]==report["paths"]
         and 0<report["distinct_masks"]<=report["paths"]<=report["references"]<=count*report["paths"]
         and set(report["queries"])=={"i","p","h"} and
         all(type(v) is int and v>0 for v in report["queries"].values()),"bad coverage")
    # This pinned fixture has no aliases, all include directories and the
    # selected header are common. Verify against independently published
    # pre-existing input counters, not counts obtained from this projection.
    prior = json.loads(read(COUNTERS)[0])
    ordinary,shared = (prior["counts"][key] for key in ("ordinary","shared"))
    totals = report["summary"]
    references = sum(d*n for rows in tables.values() for d,_,n in rows)
    need(prior["parent"]==report["parent"] and prior["timed"]==count and prior["inspected"]==slots
         and report["references"]==sum(report["queries"].values())==
             references+(1+report["directories"])*count
         and report["queries"]["i"]==report["directories"]*count
         and report["paths"]-sum(t["no_loss"] for t in totals.values())==shared["stat"]
         and totals["negative"]["cases"]-totals["negative"]["no_loss"]==shared["negative_stat"]
         and report["physical"]-totals["header"]["no_loss"]-totals["source"]["no_loss"]==shared["read"]
         and sum(lost*n for _,lost,n in tables["negative"])==ordinary["negative_stat"]
         and slots+sum(lost*n for k in ("source","header") for _,lost,n in tables[k])==ordinary["read"],
         "disagreement with archived batch counters")
    return report["summary"]


if __name__=="__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("root",nargs="?",type=Path,help="original private dates1 tree, read only")
    args = cli.parse_args()
    try:
        if args.root:
            result = analyze(args.root.resolve(strict=True))
            validate(result)
            print(json.dumps(result,sort_keys=True,indent=2))
        else:
            result = json.loads(read(HERE/"impact.json")[0])
            print(json.dumps(validate(result),sort_keys=True))
    except Exception as exc:
        print("Impact report refused",type(exc).__name__,file=sys.stderr)
        sys.exit(2)
