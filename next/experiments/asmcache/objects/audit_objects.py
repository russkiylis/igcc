#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Audit a successful one-reference proposal against the A/B/C controls, without ELF files."""
from argparse import ArgumentParser
import json
from pathlib import Path

import probe as p
import elf
import audit as chain
from audit import fields,number
from boundary import require,digest

REPORT=p.HERE/"results/probe.json"
AMD=p.HERE/"amd/results"
SCRIPTS={"probe.py":"62325066405254758223ac6f042f1b1efbea928d3fa9daa0c7ce54c5b458e961",
         "elf.py":"b77ddb52d0ec1576f2fb2292209964d3f10060c25500a65fc407d476914986e2"}
INVENTORY={"bytes","sections","symbols","relocations","groups","extended_sections","symbol_indices"}
METRICS={"moved_sections","resized_sections","unpaired_sections"}
KINDS={"rela","code","symbols","group","strings","exceptions","other"}
REL={"changed_entries","resized_sections","symbol","kind","offset","addend","different_name"}
COUNTS={"loads","changed_load","field_offset","reference_offset","from_symbol","to_symbol",
        "fragment_bytes","fragment_object_bytes","prepare_ns","fragment_assemble_ns","indexed_ns","ns"}


def control(x,row):
    fields(x,INVENTORY|{"seal","source","asm","obj","index_ns","assemble_ns"})
    require(x["seal"]==row["seal"] and x["source"]==row["source"]
            and x["asm"]==row["control_asm"] and x["obj"]==row["control"]["obj"],
            "detached control")
    flags={"extended_sections","symbol_indices"}
    require(all(type(x[k]) is bool for k in flags) and
            all(number(x[k],0 if k=="groups" else 1)
                for k in (INVENTORY-flags)|{"index_ns","assemble_ns"}),"bad ELF counts or timing")
    minimum=(elf.HEADER.size+x["sections"]*elf.SECTION.size+x["symbols"]*elf.SYMBOL.size+
             x["relocations"]*elf.RELA.size+x["symbol_indices"]*x["symbols"]*elf.U32.size)
    require(minimum<x["bytes"]<1<<29 and x["groups"]<x["sections"]<=1000000 and
            x["symbols"]<=2000000 and x["extended_sections"]==(x["sections"]>=0xff00)
            and (not x["symbol_indices"] or x["extended_sections"]),"impossible inventory")


def comparison(delta,x,y):
    fields(delta,METRICS|{"identical","length_delta","changed_payloads","relocation_fields"})
    n=min(x["sections"],y["sections"])-1
    extra=abs(x["sections"]-y["sections"])
    unknown=delta["unpaired_sections"]
    require(delta["identical"] is False and type(delta["length_delta"]) is int
            and delta["length_delta"]==y["bytes"]-x["bytes"]
            and all(number(delta[k],0) and delta[k]<=n for k in METRICS-{"unpaired_sections"})
            and number(unknown,extra) and unknown-extra<=n,"section accounting")
    changes=delta["changed_payloads"]
    rel=delta["relocation_fields"]
    for data,allowed in ((changes,KINDS),(rel,REL)):
        require(type(data) is dict and set(data)<=allowed and all(number(v) for v in data.values()),
                "unexpected change counters")
    sizes=rel.get("resized_sections",0)
    entries=rel.get("changed_entries",0)
    touched=changes.get("rela",0)
    require(sum(changes.values())<=n-unknown+extra and sizes<=delta["resized_sections"]
            and 0<=touched-sizes<=entries<=min(x["relocations"],y["relocations"])
            and bool(touched-sizes)==bool(entries)
            and all(rel.get(k,0)<=entries for k in REL-{"resized_sections"})
            and entries<=sum(rel.get(k,0) for k in ("offset","addend","kind","symbol")),
            "section or relocation counts disagree")


def trial(t,controls,change):
    fields(t,COUNTS|{"status","kind","addend","function","proposed_sha256"})
    b,c=controls["B"],controls["C"]
    require(t["status"]=="exact" and t["proposed_sha256"]==c["obj"]
            and t["function"]==change["symbol"],"unverified proposal")
    require(all(number(t[k],0 if k=="changed_load" else 1) for k in COUNTS)
            and type(t["kind"]) is int and t["kind"] in p.PCREL
            and type(t["addend"]) is int and t["addend"]==-4,"probe relocation or timing")
    require(1<t["loads"]<=min(32,b["relocations"]) and t["changed_load"]<t["loads"]
            and t["from_symbol"]!=t["to_symbol"] and max(t["from_symbol"],t["to_symbol"])<b["symbols"]
            and elf.HEADER.size+12<=t["field_offset"]<=b["bytes"]-12
            and t["field_offset"]%8==4 and t["reference_offset"]+4<=b["bytes"],
            "invalid load or symbol coordinates")
    require(t["indexed_ns"]==b["index_ns"] and t["prepare_ns"]+t["fragment_assemble_ns"]<=t["ns"]
            and t["fragment_bytes"]<(t["loads"]+1)*512
            and elf.HEADER.size<t["fragment_object_bytes"]<b["bytes"],"fragment size or timing")


def verify(doc,rows,profile):
    fields(doc,{"format","driver","assembler","scripts","controls","changes","trial"})
    require(type(doc["format"]) is int and doc["format"]==1 and doc["scripts"]==SCRIPTS
            and all(digest((p.HERE/f).read_bytes())==s for f,s in SCRIPTS.items())
            and all(doc[k]==profile[k] for k in ("driver","assembler")),"tool identity")
    controls=doc["controls"]
    fields(controls,"ABC")
    for k,x in controls.items():
        control(x,rows[k])
    changes=doc["changes"]
    fields(changes,{"AB","BC","AC"})
    for (u,v),d in changes.items():
        comparison(d,controls[u],controls[v])
    ab,bc,ac=(changes[k] for k in ("AB","BC","AC"))
    require(all(controls["B"][k]==controls["C"][k] for k in INVENTORY)
            and not any(bc[k] for k in METRICS) and bc["changed_payloads"]=={"rela":1}
            and bc["relocation_fields"]=={"changed_entries":1,"different_name":1,"symbol":1},
            "B to C is not a single relocation target change")
    # B and C differ in one symbol field. Against the same A, every other
    # field must therefore give the same count, even for a resized table.
    require(all(ab[k]==ac[k] for k in METRICS),"inconsistent A comparison")
    for key,keys,affected in (("changed_payloads",KINDS,{"rela"}),
                              ("relocation_fields",REL,{"changed_entries","different_name","symbol"})):
        for k in keys:
            require(abs(ab[key].get(k,0)-ac[key].get(k,0))<=int(k in affected),
                    "A comparisons disagree with the one-field edit")
    trial(doc["trial"],controls,rows["C"]["replay"]["changes"][0])
    return doc


def read(path,pin):
    with path.open("rb") as f:
        raw=f.read((1<<20)+1)
    require(0<len(raw)<=1<<20 and (pin is None or digest(raw)==pin),"report digest or size")
    return json.loads(raw.decode("utf8"),object_pairs_hook=chain.unique)


def inputs(amd=False):
    source=p.HERE.parent/"amd/results/chain.json" if amd else chain.CHAIN
    return read(source,chain.saved_pin(source.with_suffix(".sha256")))


def audit(path=None,expect=None,amd=False):
    docs=inputs(amd)
    rows=chain.verify(docs)
    if path is None:
        path=AMD/REPORT.name if amd else REPORT
        pin=chain.saved_pin(path.with_suffix(".sha256"))
        require(expect is None or pin==expect,"conflicting report digests")
        expect=pin
    return verify(read(path,expect),rows,docs[0]["profile"])


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("report",type=Path,nargs="?")
    cli.add_argument("--expect",help="SHA-256 for the explicit report path")
    cli.add_argument("--amd",action="store_true",help="use the separate AMD chain and result directory")
    args=cli.parse_args()
    try:
        doc=audit(args.report,args.expect,args.amd)
    except (ValueError,OSError,TypeError,KeyError,IndexError,RecursionError,OverflowError) as exc:
        cli.exit(2,f"object audit refused: {exc}\n")
    t=doc["trial"]
    print("Three controls checked. B to C matches the recorded C object digest.")
    print("One RELA symbol change",t["from_symbol"],"to",t["to_symbol"],
          "at byte",t["field_offset"],"in",doc["controls"]["B"]["bytes"],"bytes.")
    print("Report checks only. Repeating the byte comparison needs the original recordings.")
