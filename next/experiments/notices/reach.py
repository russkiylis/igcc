#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Group archived lab4 singleton entries. Do not modify a file or run a build command."""
from argparse import ArgumentParser
from collections import defaultdict
from contextlib import redirect_stdout
import gzip
from io import StringIO
import json
from pathlib import Path
import re

from subset import HERE
import survey
from survey import edit,guards,plan,require,sha

RESULTS=HERE/"results"
REACH=RESULTS/"layout.json.gz"
COPY=b"// Copyright (C) "


def marker(line):
    return (len(COPY)<len(line)<100 and line.startswith(COPY) and not line.endswith(b" ")
            and all(32<=x<=126 and x not in (63,92) for x in line))


def normalize(banner):
    return b"\n".join(b"\x01" if marker(line) else line for line in banner.split(b"\n"))


def generate(git,rows,seq,prior):
    extra=[dict(file=r["file"][:-4]+"_p.cpp") for r,k in zip(rows,seq,strict=True)
           if k=="S" and r["file"].startswith(survey.SRC)]
    files,pin=survey.extract(git,rows+extra)
    require(pin==survey.SOURCE,"pinned headers")
    layouts=[]
    for i,suffix,*rest in prior:
        if not rest:
            continue
        name=Path(rows[i]["file"])
        origin=files[str(name)]
        before=survey.sample(name,origin,files)
        require(before==[suffix,*rest],"guarded classifier")
        outer=plan.OUTER.match(origin)
        path=name.with_name(name.stem+suffix)
        first,guard,second,literal=guards.GUARDED.match(files[str(path)]).groups()
        layout=sha(b"\0".join((normalize(outer[1]),normalize(first),second,literal)))
        layouts.append([i,layout])
    return layouts


def examine(git=None,write=False):
    require(not write or git,"need Qt source trees")
    with redirect_stdout(StringIO()):
        basic=survey.verify()
    rows,times,pins=survey.inputs()
    seq=json.loads(edit.RECORD.read_bytes())["categories"]
    original=None if write else json.loads(gzip.decompress(REACH.read_bytes()))
    pairs=basic["pairs"]
    layouts=generate(git,rows,seq,pairs) if git else original["layouts"]
    require([i for i,_ in layouts]==[p[0] for p in pairs if len(p)==7] and
            all(re.fullmatch("[0-9a-f]{64}",x) for _,x in layouts),"header signatures")
    codes=dict(layouts)
    trial=[]
    for row in pairs:
        current=row[:]
        if len(current)==7:
            current[3]=codes[row[0]]
        trial.append(current)
    available=defaultdict(list)
    for i,kind in enumerate(seq):
        if kind=="S":
            args=guards.options(rows[i])
            if args and "-g3" not in args:
                available[args].append(i)
    metrics=survey.describe(rows,times,seq,trial)
    ceiling=guards.metrics(rows,times,available,3)
    report=dict(format=1,layout_script=sha(Path(__file__).read_bytes()),
                matcher=sha((HERE/"notice.inc").read_bytes()),layouts=layouts,
                strict=sha(gzip.decompress(survey.SURVEY.read_bytes())),inputs=pins,
                metrics=metrics,command_only=ceiling)
    if write:
        RESULTS.mkdir(exist_ok=True)
        buf=(json.dumps(report,separators=(",",":"),sort_keys=True)+"\n").encode()
        REACH.write_bytes(gzip.compress(buf,mtime=0))
    else:
        require(original==report,"different layout survey")
    total=survey.cost(range(len(rows)),rows,times)["ms"]["igcc"]
    for tag,items in (("strict",[v["n3"] for v in basic["metrics"].values()]),
                      ("notices",[v["n3"] for v in metrics.values()]),("command only",[ceiling])):
        count=sum(s["units"]["commands"] for s in items)
        weight=sum(s["units"]["ms"]["igcc"] for s in items)
        print(tag,"groups",sum(s["groups"] for s in items),"commands",count,
              "prior igcc task time",f"{100*weight/total:.3f}%")
    return report


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--git",type=Path)
    cli.add_argument("--write",action="store_true")
    opts=cli.parse_args()
    examine(opts.git,opts.write)
