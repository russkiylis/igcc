#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify the mark-table experiment, optionally regenerating the instrumented GCC source."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path

import mark
import timing as t
import verify_heap as heap
from timing import digest, require


def check(data):
    require(data["format"]==1 and data["rounds"]==4 and set(data["cases"])=={"action","utils"},
            "experiment shape")
    require(data["reference"]==heap.BASE and data["engine"]==dict(target="x86_64-linux-gnu",
            cc1plus="be30085fb05d60c4b28b4e9af8c1863b96e944f2a11c3eac7dcbd94ecaf9ebcc"),
            "compiler")
    require(data["unit"]=="4e30dbd3a89fba9fe76a760f327e29758c1b6b7414e8af67add6f49141736b07"
            and data["scripts"]=={n:digest((t.HERE/n).read_bytes()) for n in t.SCRIPTS}
            and data["helper"]==digest((heap.HERE/"pressure.py").read_bytes()),"experiment code")
    baseline=heap.read("parallel",json.loads((heap.RESULTS/"checksums.json").read_text()))
    require(data["source"]==baseline["source"] and data["archive"]==baseline["archive"]
            and heap.SHA.fullmatch(data["profile"]),"holdout inputs")
    for name,item in data["cases"].items():
        require(item["input"]==data["source"]["files"][name+".cpp"] and len(item["runs"])==4
                and set(item["probe"])==set(t.MODES) and set(item["checks"])==set(t.CAPACITY),"cases")
        for i,row in enumerate(item["runs"]):
            require(set(row)==set(t.MODES)|{"order"} and row["order"]==t.order(i),"trial order")
            for mode in t.MODES:
                heap.counts(row[mode],item["product"],False,heap.FAMILY[name])
        for mode,record in item["probe"].items():
            heap.counts(record,item["product"],True,heap.FAMILY[name])
            require(record["collections"]=={"action":1,"utils":2}[name],"collection count")
        for mode,obs in item["checks"].items():
            require(obs["product"]==item["product"] and len(obs["counts"])==item["probe"][mode]["collections"],
                    "control result")
            for rec in obs["counts"]:
                require(rec["size"]==t.CAPACITY[mode] and type(rec["hits"]) is int and
                        type(rec["all"]) is int and 0<rec["hits"]<rec["all"],"hit counter")
        t.ratios(name,item)


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--source",type=Path,help="patched GCC 16.2 ggc-page.cc used by igcc exp2")
    opt=cli.parse_args()
    raw=gzip.decompress((t.HERE/"results/first.json.gz").read_bytes())
    require(digest(raw)=="d69de24ac25da50918bde5b6b8c2958a4b04be0001877e8affd32247d0ce89d7" and not heap.ABSOLUTE.search(raw),"report identity")
    report=json.loads(raw)
    if opt.source:
        require(digest(mark.generate(opt.source.read_bytes()))==report["unit"],"generated source")
    check(report)
