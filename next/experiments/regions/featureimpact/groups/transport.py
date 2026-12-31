#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Control for buffered input and a different executable before attributing time to grouping."""
from argparse import ArgumentParser
from itertools import permutations
import json
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns as now

from study_groups import g,need,packed,records,signature

ORDER = list(permutations(range(3)))*2


def summarize(rows):
    need(len(rows)==len(ORDER) and all(len(row)==3 and all(type(v) is int and
         0<v<30_000_000_000 for v in row) for row in rows),"invalid sample")
    return dict(median_ns=[int(median(row[i] for row in rows)) for i in range(3)],
                ratio=[round(median(row[2]/row[i] for row in rows),5) for i in range(2)],
                wins=[sum(row[2]<row[i] for row in rows) for i in range(2)])


def study(root,original,batch):
    idx,parent,candidates = records(root)
    ordinary = packed(idx.header,idx.owners)
    flat = g.layout(idx.header,dict.fromkeys(idx.owners,1),{},1)
    grouped = g.layout(idx.header,idx.owners,idx.uses_mtime,len(idx.payloads))
    ref = signature(original,ordinary)
    single = g.run(batch,flat)
    many = g.run(batch,grouped)
    need(flat.parse(single)==(bytes.fromhex(ref),),"different whole signature")
    rows = []
    for order in ORDER:
        row = [0,0,0]
        for i in order:
            start = now()
            if i==0:
                need(signature(original,ordinary)==ref,"whole change")
            elif i==1:
                need(flat.remaining(single,g.run(batch,flat),1,frozen=True)==1,"buffered change")
            else:
                need(grouped.remaining(many,g.run(batch,grouped),candidates,frozen=True)==candidates,
                     "group change")
            row[i] = now()-start
        rows.append(row)
    need(g.run(batch,grouped)==many,"final change")
    return dict(parent=parent,paths=len(idx.owners),groups=len(grouped.roles),ns=rows,**summarize(rows))


if __name__=="__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("root",type=Path,help="original private dates1 tree, read only")
    args = cli.parse_args()
    try:
        with TemporaryDirectory() as tmp:
            result = study(args.root.resolve(strict=True),*g.build(Path(tmp).resolve()))
            print(json.dumps(result,sort_keys=True,indent=2))
    except Exception as exc:
        print("Refused",type(exc).__name__,file=sys.stderr)
        sys.exit(2)
