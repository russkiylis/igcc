#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify the reported A -> B outcomes, including refusals. A valid report may describe a miss."""
from argparse import ArgumentParser
import re

import audit_objects as a
from audit_objects import require,fields,number,digest
from snapshot import sha,canonical

ISOLATION={**a.SCRIPTS,"isolate.py":"11a410a30c86ebc1378563565fafcde45e8d7a2862b45c149f3267c610a0c3ac"}
RELAYOUT={**ISOLATION,"relayout.py":"a0cd530df2053dfdfd7fae35ade653a5e1ed50b622820c5983b80ac50c53e1c1"}
NAMES=("isolate","relayout","relayout-local")


def counts(data,allowed,minimum=0):
    require(type(data) is dict and set(data)<=allowed and all(number(v,minimum) for v in data.values()),
            "invalid counters")


def integer(v):
    return type(v) is int and abs(v)<1<<63


def differences(d,limit):
    fields(d,{"bytes","runs","first","last"})
    n=d["runs"]
    require(number(n,0) and number(d["bytes"],0) and n<=d["bytes"]<=limit
            and bool(n)==bool(d["bytes"]) and type(d["first"]) is type(d["last"]) is list
            and len(d["first"])==min(n,8) and len(d["last"])==int(n>0),"bad difference counts")
    if 0<n<=8:
        require(canonical(d["last"])==canonical(d["first"][-1:]),"last difference")
    stop=-1
    total=0
    for run in d["first"]+(d["last"] if n>8 else []):
        require(type(run) is list and len(run)==2 and all(number(v,0) for v in run)
                and stop<run[0]<run[1]<=limit,"invalid difference range")
        stop=run[1]
        total+=stop-run[0]
    require(total+max(0,n-9)<=d["bytes"] and (n>9 or total==d["bytes"]),"difference byte accounting")


def frame(x,limit):
    fields(x,{"fde","length","cie","cie_size","lsda","lsda_field"})
    require(all(number(v,0) for v in x.values()) and x["cie_size"]>=8
            and x["cie"]+x["cie_size"]<=x["fde"]<x["fde"]+x["length"]<=limit
            and x["lsda"]<limit and 16<=x["lsda_field"]<=x["length"]-4,"frame extent")


def interval(d,edit):
    require(d["function"]==edit["symbol"] and number(d["prefix"],0) and number(d["trailer"],0)
            and d["prefix"]+d["trailer"]==edit["end"]-edit["start"]-edit["size_old"]
            ==edit["trial_end"]-edit["trial_start"]-edit["size_new"],"assembly interval")
    require(type(d["line_changes"]) is list and d["line_changes"],"empty change")
    last=other=0
    for tag,i,j,k,m,left,right in d["line_changes"]:
        require(all(number(v,0) for v in (i,j,k,m)) and last<=i<=j<=edit["size_old"]
                and other<=k<=m<=edit["size_new"] and i-last==k-other
                and (i<j or k<m) and tag==("insert" if i==j else "delete" if k==m else "replace")
                and type(left) is type(right) is list and len(left)<=j-i and len(right)<=m-k
                and all(re.fullmatch("[a-z.0-9_]{1,24}",v) for v in left+right),"line changes")
        last,other=j,m


def fragments(d):
    mini,checks=d["inner"],d["checks"]
    require(type(mini) is type(checks) is dict and set(checks)<=set(mini)<=set("AB"),"fragment slots")
    missing=False
    for k,x in mini.items():
        fields(x,{"input","obj","bytes","ns","size","value","inventory"})
        inv=x["inventory"]
        fields(inv,a.INVENTORY)
        counts({n:inv[n] for n in ("bytes","relocations","groups","sections","symbols")},a.INVENTORY)
        require(sha(x["input"]) and sha(x["obj"]) and number(x["ns"]) and number(x["value"],0)
                and number(x["size"]) and number(x["bytes"]) and x["value"]+x["size"]<x["bytes"]==inv["bytes"]
                and type(inv["extended_sections"]) is type(inv["symbol_indices"]) is bool,"fragment identity")
    for k,x in checks.items():
        fields(x,{"code","full_relas","isolated_relas","unknown"}|({"annotations"}&x.keys()))
        require(d["full"][k]["size"]==mini[k]["size"],"code extent")
        differences(x["code"],mini[k]["size"])
        u=x["unknown"]
        counts(u,{"name","extra","absent","kind","addend"})
        require(number(x["full_relas"],0) and number(x["isolated_relas"],0)
                and 0<=x["full_relas"]-u["extra"]==x["isolated_relas"]-u.get("absent",0)
                and x["isolated_relas"]<=mini[k]["inventory"]["relocations"],"fragment reference counts")
        missing|=bool(x["code"]["bytes"] or any(u.values()))
        if "annotations" not in x:
            missing=True
            continue
        ann=x["annotations"]
        bits={"cie","fde","fde_prefix","lsda"}
        fields(ann,bits|{"full","isolated","lsda_bytes"})
        frame(ann["isolated"],mini[k]["bytes"])
        require(canonical(ann["full"])==canonical(d["full"][k]["frame"])
                and number(ann["lsda_bytes"]) and ann["lsda_bytes"]<=mini[k]["bytes"]
                and all(type(ann[t]) is bool for t in bits)
                and (not ann["fde"] or ann["fde_prefix"]),"annotation match")
        missing|=not all(ann[t] for t in bits)
    return missing or set(checks)!=set("AB")


def isolation(d,probe,change):
    optional={"isolated_shifts","relocations"}
    fields(d,{"prefix","trailer","line_changes","function","inner","full","checks","text",
              "symbols","annotation_changes","gaps","status"}|(optional&d.keys()))
    require(type(d["gaps"]) is list and all(type(g) is str and 0<len(g)<512 for g in d["gaps"])
            and sorted(set(d["gaps"]))==d["gaps"]
            and d["status"]==("refused" if d["gaps"] else "checks passed"),"isolation status")
    interval(d,change)
    fields(d["full"],"AB")
    for k,f in d["full"].items():
        x=probe["controls"][k]
        fields(f,{"digest","value","size","section","text_bytes","ns"}|({"frame"}&f.keys()))
        require(f["digest"]==x["obj"] and number(f["value"],0) and number(f["ns"])
                and number(f["size"]) and number(f["section"]) and f["section"]<x["sections"]
                and number(f["text_bytes"]) and f["value"]+f["size"]<=f["text_bytes"]<x["bytes"],
                "control extent")
        if "frame" in f:
            frame(f["frame"],x["bytes"])
    l,r=d["full"]["A"],d["full"]["B"]
    t=d["text"]
    fields(t,{"prefix","tail","tail_delta","section_delta","end_aligned"})
    require(l["section"]==r["section"] and l["value"]==r["value"] and integer(t["section_delta"])
            and r["text_bytes"]-l["text_bytes"]==t["section_delta"] and integer(t["tail_delta"])
            and t["tail_delta"]==t["section_delta"]-r["size"]+l["size"],"text positions")
    lengths=[f["text_bytes"]-f["value"]-f["size"] for f in (l,r)]
    differences(t["prefix"],l["value"])
    require((t["tail"] is None)==bool(t["tail_delta"]) and
            (t["end_aligned"] is not None)==bool(t["tail_delta"] and min(lengths)),"tail coverage")
    for name in ("tail","end_aligned"):
        if t[name] is not None:
            differences(t[name],min(lengths))
    fields(d["annotation_changes"],{".eh_frame",".gcc_except_table"})
    for delta in d["annotation_changes"].values():
        if "delta" in delta:
            fields(delta,{"delta"})
            require(integer(delta["delta"]) and delta["delta"]!=0,"false annotation size change")
        else:
            differences(delta,probe["controls"]["A"]["bytes"])
    fields(d["symbols"],{"moved","resized","unknown"})
    counts(d["symbols"],set(d["symbols"]))
    missing=fragments(d) or t["prefix"]["bytes"] or t["tail_delta"] or t["tail"]["bytes"] or d["symbols"]["unknown"]
    if "isolated_shifts" in d:
        shifts=d["isolated_shifts"]
        require(type(shifts) is dict and shifts and all(str(int(k))==k and number(v) for k,v in shifts.items())
                and set(d["inner"])==set("AB") and all(sum(shifts.values())==x["isolated_relas"]
                for x in d["checks"].values()),"isolated shift counts")
    if "relocations" in d:
        rel=d["relocations"]
        fields(rel,{"changed","unknown"})
        counts(rel["changed"],{"offset","addend"},1)
        counts(rel["unknown"],{"offset","addend","unmapped"},1)
        actual=probe["changes"]["AB"]["relocation_fields"]
        require("isolated_shifts" in d and all(rel["changed"].get(k,0)==actual.get(k,0)
                for k in ("offset","addend")),"relocation observations differ")
        missing|=bool(rel["unknown"])
    else:
        missing=True
    require(not missing or d["gaps"],"unreported difference")


def attempt(t,probe,obs,local):
    require(number(t["ns"]),"attempt duration")
    if t["status"]=="refused":
        fields(t,{"status","reason","ns"})
        require(type(t["reason"]) is str and 0<len(t["reason"])<512,"missing refusal reason")
        return
    require(t["status"] in ("exact","mismatch"),"attempt status")
    accepted=t["status"]=="exact"
    x,y=probe["controls"]["A"],probe["controls"]["B"]
    names={"status","symbol","body_delta","text_delta","metadata","alignment","padding","symbols","crossed",
           "relocations","moved_sections","local_calls","old_assemble_ns","new_assemble_ns","literal_input_bytes",
           "bytes","obj","ns","base_assemble_ns","control_assemble_ns"}
    if not accepted:
        names.add("comparison")
        if t["bytes"]==y["bytes"]:
            names.add("mismatch")
    fields(t,names)
    require(all(number(t[k]) for k in names if k.endswith("_ns"))
            and t["ns"]>=t["old_assemble_ns"]+t["new_assemble_ns"]
            and number(t["bytes"]) and sha(t["obj"]) and (t["obj"]==y["obj"])==accepted
            and t["symbol"]==obs["function"] and integer(t["body_delta"]) and integer(t["text_delta"])
            and all(number(t[k],0) for k in ("local_calls","literal_input_bytes","moved_sections")),
            "proposal identity or duration")
    al=t["alignment"]
    pads=t["padding"]
    require(number(al,0) and al<=64 and al&(al-1)==0 and type(pads) is list and len(pads)==2
            and all(number(k,0) and k<max(al,1) for k in pads)
            and t["text_delta"]==t["body_delta"]+pads[1]-pads[0],"proposal padding")
    if local:
        counts(t["crossed"],{"call","jmp","lea"},1)
    else:
        require(t["crossed"] is None,"unexpected disassembly")
    fields(t["metadata"],{"fde_bytes","lsda_bytes"})
    counts(t["metadata"],set(t["metadata"]),1)
    fields(t["symbols"],{"moved","resized"})
    counts(t["symbols"],set(t["symbols"]))
    rel=t["relocations"]
    fields(rel,{"offset","addend","entries"})
    counts(rel,set(rel))
    require(max(rel["offset"],rel["addend"])<=rel["entries"]<=min(x["relocations"],rel["offset"]+rel["addend"])
            and t["moved_sections"]<x["sections"] and t["symbols"]["resized"]>0,"proposal counts")
    if accepted:
        actual=probe["changes"]["AB"]
        refs=actual["relocation_fields"]
        require(t["bytes"]==y["bytes"] and t["body_delta"]==obs["full"]["B"]["size"]-obs["full"]["A"]["size"]
                and t["text_delta"]==obs["text"]["section_delta"] and t["moved_sections"]==actual["moved_sections"]
                and rel==dict(offset=refs.get("offset",0),addend=refs.get("addend",0),
                              entries=refs.get("changed_entries",0)),"proposal inconsistent with control")
    else:
        a.comparison(t["comparison"],dict(x,bytes=t["bytes"]),y)
        if "mismatch" in t:
            differences(t["mismatch"],y["bytes"])
            require(t["mismatch"]["bytes"]>0,"empty mismatch")


def verify(docs,probe,change):
    components=(ISOLATION,RELAYOUT,RELAYOUT)
    require(len(docs)==3 and all(digest((a.p.HERE/k).read_bytes())==pin for k,pin in RELAYOUT.items()),
            "changed tools or inputs")
    seals={k:probe["controls"][k]["seal"] for k in "AB"}
    reports=[]
    for i,(doc,tools) in enumerate(zip(docs,components,strict=True)):
        fields(doc,{"format","scripts","seals","report"}|({"objdump"} if i else {"driver","assembler"}))
        require(type(doc["format"]) is int and doc["format"]==1 and doc["scripts"]==tools
                and doc["seals"]==seals,"wrong scripts or generation")
        r=doc["report"]
        if not i:
            require(all(doc[k]==probe[k] for k in ("driver","assembler")),"wrong compiler")
            isolation(r,probe,change)
        else:
            require(doc["objdump"] is None if i==1 else sha(doc["objdump"]),"wrong disassembly mode")
            attempt(r,probe,reports[0],i==2)
        reports.append(r)
    plain,local=reports[1:]
    if plain["status"]!="refused" and local["status"]!="refused":
        shared={"symbol","body_delta","text_delta","metadata","alignment","padding","symbols",
                "relocations","moved_sections","local_calls","literal_input_bytes","bytes"}
        require(all(plain[k]==local[k] for k in shared),"local references changed the layout")
        altered=bool(local["crossed"] and local["text_delta"])
        require((plain["obj"]!=local["obj"])==altered,"inconsistent disassembly correction")
    return reports


def audit(amd=False):
    probe=a.audit(amd=amd)
    rows=a.chain.verify(a.inputs(amd))
    folder=a.AMD if amd else a.REPORT.parent
    docs=[a.read(folder/(k+".json"),a.chain.saved_pin(folder/(k+".sha256"))) for k in NAMES]
    return verify(docs,probe,rows["B"]["replay"]["changes"][0])


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--amd",action="store_true")
    args=cli.parse_args()
    try:
        records=audit(args.amd)
    except (ValueError,OSError,TypeError,KeyError,IndexError,RecursionError,OverflowError) as exc:
        cli.exit(2,f"loop audit refused: {exc}\n")
    print("Isolation",records[0]["status"],records[0]["gaps"])
    for name,r in zip(NAMES[1:],records[1:],strict=True):
        print(name,r["status"],r.get("reason",""),"attempt %.6f s"%(r["ns"]/1e9))
        if "control_assemble_ns" in r:
            print("  Independent B assembler %.6f s. Sum of measured stages %.6f s."%
                  (r["control_assemble_ns"]/1e9,(r["ns"]+r["control_assemble_ns"])/1e9))
        else:
            print("  Stopped before running a fallback. No measured fallback time.")
    print("Report consistency only. A refused or mismatching attempt provides no replacement.")
