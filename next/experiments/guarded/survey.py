#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Screen the lab4 single-source population for one more pair of literal include shapes."""
from argparse import ArgumentParser
from collections import Counter,defaultdict
import gzip
import json
from pathlib import Path
import re
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]/"review"))
import qt_edit as edit
import qt_guards as guards
from qt_groups import cost,extract,inputs,plan,require,sha,SRC

SURVEY=HERE/"results/survey.json.gz"
SOURCE="dc8e816c634081e5236d6d331f60de5a5f6f92c64bb39880fe390c12ca6c3551"
SUFFIX=(".h","_p.h")
NAME=rb"[A-Z][A-Z0-9_]{0,60}_H"
HEADER=rb"[A-Za-z0-9_][A-Za-z0-9_.+/-]*"


def sample(path,source,lookup):
    outer=plan.OUTER.match(source)
    if not outer or not outer.end()<min(len(source),8192):
        return
    for tail in SUFFIX:
        head=path.with_name(path.stem+tail)
        if head.name.encode()!=outer[2]:
            continue
        header=lookup.get(str(head),b"")
        inner=guards.GUARDED.match(header)
        entry=[tail]
        if not inner or not inner.end()<min(len(header),8192):
            return entry
        first,identifier,second,token=inner.groups()
        if not (re.fullmatch(NAME,identifier) and guards.literal(token)
                and re.fullmatch(HEADER,token[1:-1])):
            return entry
        # Exact bytes including all comments and newlines, except for the two
        # guard tokens and the initial header name in the .cpp file.
        layout=sha(b"\0".join((outer[1],first,second,token)))
        return [tail,token.decode(),layout,identifier.decode(),outer.end(),inner.end()]


def collect(git,rows,seq):
    extra=[dict(file=r["file"][:-4]+"_p.cpp") for r,k in zip(rows,seq,strict=True)
           if k=="S" and r["file"].startswith(SRC)]
    files,pin=extract(git,rows+extra)
    require(pin==SOURCE,"expanded source set changed")
    pairs={}
    for i,(row,code) in enumerate(zip(rows,seq,strict=True)):
        if code!="S":
            continue
        path=Path(row["file"])
        info=sample(path,files[str(path)],files)
        if info:
            pairs[i]=info
    return [[i,*item] for i,item in pairs.items()]


def describe(rows,times,seq,pairs):
    indices=[item[0] for item in pairs]
    require(indices==sorted(set(indices)) and all(type(i) is int and 0<=i<len(rows)
            and seq[i]=="S" for i in indices),"bad sample")
    metrics={}
    for suffix in SUFFIX:
        hits=[]
        groups=defaultdict(list)
        names={}
        for i,kind,*details in pairs:
            require(kind in SUFFIX,"unknown header type")
            if kind!=suffix:
                continue
            hits.append(i)
            if not details:
                continue
            literal,layout,guard,outer,inner=details
            require(guards.literal(literal.encode()) and re.fullmatch(HEADER,literal.encode()[1:-1])
                    and re.fullmatch(NAME,guard.encode()) and re.fullmatch("[0-9a-f]{64}",layout)
                    and type(outer) is type(inner) is int and 0<outer<8192 and 2*len(guard)<inner<8192,
                    "bad shape")
            args=guards.options(rows[i])
            # Includes the one -g3 case. Keeping verbose debug per file
            # matches the restriction in the released planner.
            if args is None or "-g3" in args:
                continue
            groups[args,literal,layout].append(i)
            names[i]=guard
        unique={}
        for k,v in groups.items():
            # Disallow ambiguous guards within a candidate group.
            counts=Counter(names[i] for i in v)
            unique[k]=[i for i in v if counts[names[i]]==1]
        metrics[suffix]=dict(paired=len(hits),shape=len(names),**{
            "n"+str(n):guards.metrics(rows,times,unique,n) for n in (3,5)})
    return metrics


def verify(git=None,write=False):
    rows,times,ids=inputs()
    plan_data=json.loads(edit.RECORD.read_bytes())
    seq=plan_data["categories"]
    require(plan_data["inputs"]==ids and plan_data["scripts"]==edit.scripts()
            and len(seq)==len(rows)==8691 and seq.count("S")==3653,"lab4 preflight changed")
    require(not write or git,"need pinned source inputs")
    old=None if write else json.loads(gzip.decompress(SURVEY.read_bytes()))
    pairs=collect(git,rows,seq) if git else old["pairs"]
    report=dict(format=1,sources=SOURCE,inputs=ids,preflight=sha(edit.RECORD.read_bytes()),
                rules={p.name:sha(p.read_bytes()) for p in (Path(__file__),HERE/"guards.inc",
                          Path(guards.__file__),Path(edit.__file__))},
                pairs=pairs,metrics=describe(rows,times,seq,pairs))
    if write:
        SURVEY.parent.mkdir(exist_ok=True)
        raw=(json.dumps(report,sort_keys=True,separators=(",",":"))+"\n").encode()
        SURVEY.write_bytes(gzip.compress(raw,mtime=0))
    else:
        require(report==old,"survey changed")
    total=cost(range(len(rows)),rows,times)["ms"]["igcc"]
    for tail,stat in report["metrics"].items():
        print(tail,stat["paired"],"named",stat["shape"],"compatible shapes")
        for size in ("n3","n5"):
            row=stat[size]
            print(size,row["groups"],"groups",*(f"{k} {row[k]['commands']} ({100*row[k]['ms']['igcc']/total:.3f}%)"
                  for k in ("units","later")),"largest",row["largest"][:2])
    return report


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--git",type=Path)
    p.add_argument("--write",action="store_true")
    opts=p.parse_args()
    verify(opts.git,opts.write)
