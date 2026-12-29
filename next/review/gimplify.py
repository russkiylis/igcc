#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Account for every index row in cp-gimplify.cc without counting macro invocations as functions."""
from argparse import ArgumentParser
import gzip
from hashlib import sha256
from pathlib import Path

HERE=Path(__file__).resolve().parent
PATH="gcc/cp/cp-gimplify.cc"
SOURCE="579b5c69700abe1f667834457ef18456842237485532da1645227d4a27fc5b44"
INDEX="347c8cd4aa017624472325d1477e7d578355ee396ceb1c9235fa046be05db780"
NOTES="e543e04b86fd0b60265943341afae4eb2fb7eb137bb2584e7d620d7d1cfd8724"
# Each has a standalone row in the automated index. In the GNU source
# it is part of the function whose opening line appears in column two.
EXCLUDED={
    286:("OMP_FOR_GIMPLIFYING_P",272),
    532:("FOR_EACH_CLONE",526),
    2715:("TREE_ADDRESSABLE",2698),
    2725:("TREE_ADDRESSABLE",2698),
    3110:("OMP_CLAUSE_SHARED_FIRSTPRIVATE",3072),
    3111:("OMP_CLAUSE_SHARED_READONLY",3072),
    3918:("FOR_EACH_VEC_SAFE_ELT",3341),
    4349:("TREE_PUBLIC",4326),
    4352:("DECL_EXTERNAL",4326),
}
RECORD=4241


def need(condition,reason):
    if not condition:
        raise ValueError(reason)


def check(source=None,inventory=None):
    notes=[line.split("\t")[:6] for line in (HERE/"notes.tsv").read_text().splitlines()
           if line.startswith(PATH+"\t")]
    notes.sort(key=lambda row:int(row[1]))
    text="".join("\t".join(row)+"\n" for row in notes)
    need(sha256(text.encode()).hexdigest()==NOTES,"review spans changed")
    spans={int(row[1]):row for row in notes}
    need(len(spans)==len(notes)==90 and set(spans).isdisjoint(EXCLUDED),"duplicate or spurious definition")
    need(spans[RECORD][3:5]==["source_location_table_entry","1"],"review the GTY record separately")
    for start,(_,parent) in EXCLUDED.items():
        need(parent<start<=int(spans[parent][2]),"excluded node outside reviewed function")
    if source:
        raw=(source/PATH).read_bytes()
        need(sha256(raw).hexdigest()==SOURCE,"expected GNU GCC 16.2.0")
        lines=raw.split(b"\n")
        for start,(_,_,end,name,_,digest) in spans.items():
            data=b"\n".join(lines[start-1:int(end)]).strip()
            if start==RECORD:
                data=data.removesuffix(b";")
            need(sha256(data).hexdigest()==digest,"source changed at "+name)
    if inventory:
        with gzip.open(inventory,"rt") as stream:
            defs=[x for x in stream if x.startswith(PATH+"\t")]
        need(sha256("".join(defs).encode()).hexdigest()==INDEX,"unexpected index")
        other={}
        for line in defs:
            row=line.rstrip("\n").split("\t")
            where=int(row[1])
            if where in spans:
                need(spans[where]==row,"inconsistent span")
            else:
                other[where]=row[3]
        need(other=={k:v[0] for k,v in EXCLUDED.items()} and len(defs)==99,"unclassified row")
    print(f"{PATH}: 89 functions or methods, 1 record, 9 macro matches excluded")


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--source",type=Path,help="extracted GCC 16.2.0")
    cli.add_argument("--inventory",type=Path,help="definitions.tsv.gz from inventory.py")
    opts=cli.parse_args()
    check(opts.source,opts.inventory)
