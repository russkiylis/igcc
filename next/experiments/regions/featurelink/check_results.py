#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check linked_dates format 2 or body_pair format 1 without compiling or linking.

A sibling .parent.json.gz is used when present. Pass --parent for another
location. With the parent, reconstruct the original 47 output pairs and the
expected aggregate after replacing only the edited object's digest.
"""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
from statistics import median
import sys

if __name__=="__main__":
    sys.dont_write_bytecode = True

import linked_dates as bench
from linked_dates import canonical, digest, m, need, read

# The 46 ordinary translation units are identical in the archived Mac fixture
# and the original Unix inventory. The generated moc unit follows all 46.
SOURCES = "099d765cf30058c9511023e50bd16a43c95a0e83468d066b4088d117a14d904c"
MEMBERS = "841bee95907652dcb17a8dcea577c6edc9b7beb08552db0cf7d79f481aeadd72"
EDIT = dict(name="inputeventcommand.cpp",
            before="ae8be7dfe6f92cc2ab0b66efc29a17b17bf76fa6ed318e0b7706c8ba99c4b85f",
            after="aaea8036c033bb705372956cbba66a8cd54717bb0941736724fdec45dd2f0828")
COMMON = {"format","parent","scripts","main","measurement","reverse","order","runs"}
BODY_FIELDS = {"edit","benchmark","counts","previous"}
PHASES = ("setup_lookup_ns","compile_restore_ns","archive_ns","link_ns")
OUTPUTS = ("products","members","archive","app")
SIDES = ("gcc","batch")


def decode(raw):
    def unique(fields):
        result = dict(fields)
        need(len(result)==len(fields),"duplicate JSON key")
        return result
    data = json.loads(raw,object_pairs_hook=unique)
    need(type(data) is dict,"expected a JSON object")
    return data


def checksum(value):
    return type(value) is str and m.slots.HEX.fullmatch(value) and value!=digest(b"")


def check_sources(inputs):
    need(len(inputs)==46 and digest(canonical(inputs))==SOURCES,"different library sources")
    names = [*sorted(inputs),bench.wide.MOC]
    members = "".join(Path(name).with_suffix(".o").name+"\n" for name in names).encode()
    need(digest(members)==MEMBERS,"wrong archive members or order")


def check_parent(path,expected,product,current,source):
    raw = read(path)[0]
    need(digest(raw)==expected,"wrong parent file")
    prior = decode(gzip.decompress(raw))
    m.validate_dates(prior,source)
    ctx,rows,info = prior["context"],prior["rows"],prior["summary"]
    need(ctx["kind"]=="object" and not ctx["skipped"] and len(rows)==info["clean"]==47,
         "expected complete native parent")
    check_sources({n:v for n,v in ctx["sources"].items() if n!=bench.wide.MOC})
    need(info["decisions"]=={"candidate":41,"observed":3,"visit-count":3} and
         info["changed_products"]==sorted(bench.CHANGED) and info["changed_deps"]==[] and
         rows[EDIT["name"]]["decision"]!="candidate","different parent edit or decisions")
    expected_outputs = {name:row["reference"] for name,row in rows.items()}
    need(digest(canonical(expected_outputs))==product,"different original object or depfile")
    if "edited" in current:
        original = expected_outputs[EDIT["name"]]
        need(original["output"]!=current["edited"],"unchanged C++ object")
        expected_outputs[EDIT["name"]] = dict(original,output=current["edited"])
        need(digest(canonical(expected_outputs))==current["products"],
             "different edited object, other object or depfile")


def check_row(row,side,body=False):
    outputs = (*OUTPUTS,"edited") if body else OUTPUTS
    need(type(row) is dict and set(row)=={*PHASES,"total_ns","hits",*outputs},"row fields")
    need(all(type(row[k]) is int and row[k]>0 for k in (*PHASES,"total_ns")) and
         sum(row[k] for k in PHASES)==row["total_ns"],"invalid measured interval")
    need(type(row["hits"]) is int and row["hits"]==(41 if side=="batch" else 0),
         "unexpected hit count")
    need(all(checksum(row[k]) for k in outputs) and row["members"]==MEMBERS,
         "bad output hash or member list")
    return tuple(row[k] for k in outputs)


def validate(data,parent=None,source=None):
    need(type(data) is dict and type(data.get("format")) is int and data["format"] in (1,2),
         "unsupported linked report")
    body = data["format"]==1
    need(set(data)==(COMMON|BODY_FIELDS if body else COMMON),"report fields")
    need(checksum(data["parent"]) and data["scripts"]==m.scripts()
         and data["main"]==digest(bench.MAIN),"incorrect input hashes")
    linked = digest(Path(bench.__file__).read_bytes())
    if body:
        import body_pair
        need(data["benchmark"]==linked and
             data["measurement"]==digest(Path(body_pair.__file__).read_bytes()),"body scripts")
        need(data["edit"]==EDIT and data["counts"]==[1,7] and
             all(type(n) is int for n in data["counts"]),"changed input or consumer result")
        check_row(data["previous"],"batch")
    else:
        need(data["measurement"]==linked,"linked script")
    runs = data["runs"]
    need(type(data["reverse"]) is bool and type(runs) is list and
         len(runs) in ((2,4) if body else (1,2,4)),"invalid round count or direction")
    first = list(reversed(SIDES)) if data["reverse"] else list(SIDES)
    need(data["order"]==[first if i%2==0 else first[::-1] for i in range(len(runs))],
         "wrong side order")
    baseline = None
    for pair in runs:
        need(type(pair) is dict and set(pair)==set(SIDES),"missing side")
        gcc = check_row(pair["gcc"],"gcc",body)
        batch = check_row(pair["batch"],"batch",body)
        need(gcc==batch,"different products, archive or executable")
        if baseline is None:
            baseline = gcc
        need(gcc==baseline,"different outputs across rounds")
    current = runs[0]["gcc"]
    initial = data["previous"] if body else current
    if body:
        need(all(initial[k]!=current[k] for k in ("products","archive","app")),
             "body edit did not reach all expected outputs")
    if source is not None:
        paths = bench.wide.inventory(source)
        check_sources({p.name:digest(read(p)[0]) for p in paths})
        if body:
            original = read(source/"commands"/EDIT["name"])[0]
            need(digest(original)==EDIT["before"] and digest(body_pair.mutate(original))==EDIT["after"],
                 "different C++ edit")
    if parent is not None:
        check_parent(parent,data["parent"],initial["products"],current,source)
    totals = {s:[p[s]["total_ns"] for p in runs] for s in SIDES}
    ratios = [a/b for a,b in zip(totals["gcc"],totals["batch"],strict=True)]
    return dict(experiment="body_pair" if body else "linked_dates",pairs=len(runs),
                parent_checked=parent is not None,sources_checked=source is not None,
                median_ns={s:median(values) for s,values in totals.items()},
                paired_gcc_over_batch=median(ratios),batch_lower=sum(r>1 for r in ratios))


def check(report,parent=None,source=None):
    if parent is None:
        sibling = report.with_suffix(".parent.json.gz")
        if sibling.exists() or sibling.is_symlink():
            parent = sibling
    return validate(decode(read(report)[0]),parent,source)


if __name__=="__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("report",type=Path)
    cli.add_argument("--parent",type=Path,help="exact original compressed datestring report")
    cli.add_argument("--source",type=Path,help="original QmlPuppetCommunication source directory")
    args = cli.parse_args()
    try:
        result = check(args.report,args.parent,args.source)
    except (OSError,ValueError,KeyError,TypeError,EOFError) as error:
        cli.error(str(error))
    print(json.dumps(result,sort_keys=True))
