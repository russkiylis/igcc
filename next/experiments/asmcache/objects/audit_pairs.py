#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check four alternating pairs against the verified one-symbol edit and print paired costs."""
from argparse import ArgumentParser
from pathlib import Path
from statistics import median

import audit_objects as a
from audit_objects import fields,number,require

REPORT=a.REPORT.with_name("pairs.json")
TIMER="5a61e1a8890bbfe914f4e2d9eaaf4a95727dc539104200d19d4e3cf9a451775f"
PHASES={"load_ns","index_ns","proposal_ns","write_release_ns"}
CLOCK={"ns","produce_ns","read_check_ns"}


def verify_pairs(pairs,x,original):
    require(type(pairs) is list and len(pairs)==4,"need four pairs")
    for i,pair in enumerate(pairs):
        fields(pair,{"full","replace","order"})
        order=["full","replace"] if i%2==0 else ["replace","full"]
        require(pair["order"]==order,"order")
        for method in order:
            row=pair[method]
            extra=PHASES|{"trial"} if method=="replace" else set()
            fields(row,CLOCK|{"obj","bytes"}|extra)
            require(number(row["bytes"]) and row["bytes"]==x["bytes"] and row["obj"]==x["obj"]
                    and all(number(row[k]) for k in CLOCK)
                    and row["ns"]==row["produce_ns"]+row["read_check_ns"],"output or timing")
        r=pair["replace"]
        require(all(number(r[k]) for k in PHASES) and sum(r[k] for k in PHASES)<=r["produce_ns"],
                "replacement accounting")
        trial=r["trial"]
        fields(trial,set(original)-{"indexed_ns","ns","status"})
        for k,v in trial.items():
            if k in ("prepare_ns","fragment_assemble_ns"):
                require(number(v),"trial timing")
            else:
                require(type(v) is type(original[k]) and v==original[k],"different proposal")
        require(trial["prepare_ns"]+trial["fragment_assemble_ns"]<=r["proposal_ns"],"fragment timing")
    return pairs


def verify(doc,probe,change):
    fields(doc,{"format","scripts","driver","assembler","seals","files","base_assemble_ns","pairs"})
    require(type(doc["format"]) is int and doc["format"]==1 and number(doc["base_assemble_ns"])
            and doc["scripts"]=={**a.SCRIPTS,"time_objects.py":TIMER}
            and a.digest((a.p.HERE/"time_objects.py").read_bytes())==TIMER
            and all(doc[k]==probe[k] for k in ("driver","assembler")),"different timer or tools")
    controls=probe["controls"]
    require(doc["seals"]=={k:v["seal"] for k,v in controls.items()},"wrong generation")
    files=doc["files"]
    fields(files,{"B.o","before","after","sample.s"})
    for info in files.values():
        require(type(info) is list and len(info)==2 and number(info[0]) and a.chain.sha(info[1]),
                "bad staged data")
    b,c=controls["B"],controls["C"]
    require(files["B.o"]==[b["bytes"],b["obj"]] and files["sample.s"][1]==c["asm"]
            and change["trial_end"]<files["sample.s"][0]<a.p.LIMIT
            and files["before"][0]==change["end"]-change["start"]
            and files["after"][0]==change["trial_end"]-change["trial_start"]
            and len({v[1] for v in files.values()})==4,"input identity")
    return verify_pairs(doc["pairs"],c,probe["trial"])


def audit(path=None,expect=None,amd=False):
    probe=a.audit(amd=amd)
    if path is None:
        path=a.AMD/REPORT.name if amd else REPORT
        pin=a.chain.saved_pin(path.with_suffix(".sha256"))
        require(expect is None or pin==expect,"conflicting report digests")
        expect=pin
    # The probe audit has also checked the chain, including identities of both edited bodies.
    docs=a.inputs(amd)
    change=a.chain.verify(docs)["C"]["replay"]["changes"][0]
    return verify(a.read(path,expect),probe,change)


def summary(pairs,field):
    full=[r["full"][field]/1e9 for r in pairs]
    patch=[r["replace"][field]/1e9 for r in pairs]
    saved=[a-b for a,b in zip(full,patch,strict=True)]
    ratio=[a/b for a,b in zip(full,patch,strict=True)]
    percent=[100*(1-b/a) for a,b in zip(full,patch,strict=True)]
    return dict(full=full,replace=patch,saved=saved,ratio=ratio,reduction=percent)


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("report",type=Path,nargs="?")
    cli.add_argument("--expect",help="SHA-256 for the explicit report path")
    cli.add_argument("--amd",action="store_true",help="use the separate AMD chain and result directory")
    args=cli.parse_args()
    try:
        pairs=audit(args.report,args.expect,args.amd)
    except (ValueError,OSError,TypeError,KeyError,IndexError,RecursionError,OverflowError) as exc:
        cli.exit(2,f"paired audit refused: {exc}\n")
    for field in ("produce_ns","ns"):
        print("Until output is written" if field=="produce_ns" else "Including readback and SHA-256")
        for key,items in summary(pairs,field).items():
            unit={"reduction":"%","ratio":"x"}.get(key,"s")
            print(f"{key} median {median(items):.4f} {unit} range {min(items):.4f} to {max(items):.4f}")
    print("Only the assembler stage of one supported edit. Report checks only.")
