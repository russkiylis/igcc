#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""A/B diagnostics for a whole loop function, its exception table and unwind record."""
from argparse import ArgumentParser
from collections import Counter
from difflib import SequenceMatcher
import json
import os
from pathlib import Path
import re
from subprocess import SubprocessError
from tempfile import TemporaryDirectory

import elf
import probe as p
from boundary import require,digest

TEXT=b".text"
EH=b".eh_frame"
EXC=b".gcc_except_table"


def section(obj,name):
    choices=[i for i in range(1,len(obj.sections)) if obj.name(i)==name]
    require(len(choices)==1,"not one "+name.decode("ascii"))
    return choices[0]


def ordered(obj,code):
    return sorted((r for i in obj.relas.get(code,()) for r in obj.reloc(i)),key=lambda r:r.offset)


def frame(obj,f):
    """Accept only ordinary 32-bit FDE lengths and pcrel sdata4 pointers to text."""
    eh,exc=section(obj,EH),section(obj,EXC)
    data=obj.payload(eh)
    refs=ordered(obj,eh)
    entries={}
    at=0
    while at<len(data):
        require(at+4<=len(data),"partial frame size")
        size=elf.U32.unpack_from(data,at)[0]
        if size==0:
            require(not any(data[at:]),"data after end marker")
            break
        end=at+4+size
        require(4<=size and end<=len(data),"frame bounds")
        entries[at]=end
        at=end
    hits=[r for r in refs if obj.symbols[r.symbol].section==f.section
          and obj.symbols[r.symbol].value+r.addend==f.value]
    require(len(hits)==1 and hits[0].kind==2,"ambiguous frame relocation")
    start=hits[0].offset-8
    require(start in entries and entries[start]>=start+16,"unexpected FDE field")
    end=entries[start]
    cie=start+4-elf.U32.unpack_from(data,start+4)[0]
    require(cie in entries and entries[cie]<=start and not any(data[cie+4:cie+8]),
            "CIE location")
    require(elf.U32.unpack_from(data,start+12)[0]==f.size,"FDE address range")
    slots=[r for r in refs if start<=r.offset<end]
    require(len(slots)==2 and slots[0]==hits[0] and slots[1].kind==2,"unexpected FDE references")
    lsda=slots[1]
    sym=obj.symbols[lsda.symbol]
    require(sym.section==exc and 0<=sym.value+lsda.addend<obj.sections[exc].size,
            "unexpected LSDA target")
    return dict(fde=start,length=end-start,cie=cie,cie_size=entries[cie]-cie,
                lsda=sym.value+lsda.addend,lsda_field=lsda.offset-start)


def differences(a,b):
    require(len(a)==len(b),"unequal interval lengths")
    n=0
    runs=[]
    for i,(u,v) in enumerate(zip(a,b,strict=True)):
        if u!=v:
            n+=1
            if not runs or runs[-1][1]!=i:
                runs.append([i,i+1])
            else:
                runs[-1][1]+=1
    return dict(bytes=n,runs=len(runs),first=runs[:8],last=runs[-1:])


def body(obj,f):
    return obj.payload(f.section)[f.value:f.value+f.size]


def annotation(obj,f):
    meta=frame(obj,f)
    raw=obj.payload(section(obj,EH))
    a=meta["fde"]
    c=meta["cie"]
    return (meta,raw[a:a+meta["length"]],raw[c:c+meta["cie_size"]],
            obj.payload(section(obj,EXC))[meta["lsda"]:])


def annotations(big,mini,gaps):
    x,xdata,xcie,xlsda=annotation(*big)
    y,ydata,ycie,ylsda=annotation(*mini)
    # CIE pointer and final DW_CFA_nop padding may depend on other FDEs.
    match=dict(cie=xcie==ycie,fde=xdata[8:]==ydata[8:],
               fde_prefix=xdata[8:].rstrip(b"\0")==ydata[8:].rstrip(b"\0"),
               lsda=xlsda.startswith(ylsda),lsda_bytes=len(ylsda))
    if not match["cie"] or not match["fde"] or not match["lsda"]:
        gaps.append("annotation context")
    return dict(full=x,isolated=y,**match)


def offsets(before,after):
    a,f=before
    b,g=after
    left,right=a.inside(f),b.inside(g)
    require(len(left)==len(right) and len(left)>0,"different fragment relocation count")
    moves={}
    for u,v in zip(left,right,strict=True):
        require((a.symbols[u.symbol].name,u.kind,u.addend)==(b.symbols[v.symbol].name,v.kind,v.addend),
                "fragment relocation identity changed")
        require(u.offset-f.value not in moves,"overlapping relocation")
        moves[u.offset-f.value]=v.offset-g.value
    return moves


def compare_fragment(big,mini,gaps):
    a,f=big
    m,h=mini
    require(f.size==h.size,"isolated function size")
    actual,part=body(*big),body(*mini)
    mismatch=differences(actual,part)
    fullrefs=a.inside(f)
    minirefs=m.inside(h)
    old={r.offset-f.value:r for r in fullrefs}
    fresh={r.offset-h.value:r for r in minirefs}
    require(len(old)==len(fullrefs) and len(fresh)==len(minirefs),"ambiguous code relocation")
    unknown=Counter()
    for off,item in fresh.items():
        if off not in old:
            unknown["absent"]+=1
            continue
        target=old[off]
        if target.kind!=item.kind:
            unknown["kind"]+=1
        if target.addend!=item.addend:
            unknown["addend"]+=1
        if a.symbols[target.symbol].name!=m.symbols[item.symbol].name:
            unknown["name"]+=1
    unknown["extra"]=len(set(old)-set(fresh))
    if mismatch["bytes"] or any(unknown.values()):
        gaps.append("unresolved function bytes or relocation identities")
    return dict(code=mismatch,full_relas=len(old),isolated_relas=len(fresh),unknown=dict(unknown))


def relocation_model(a,b,f,g,moves,gaps):
    end=f.value+f.size
    shift=g.size-f.size
    counters=Counter()
    unknown=Counter()
    for i,sec in enumerate(a.sections):
        if sec.kind!=elf.SHT_RELA:
            continue
        other=b.sections[i]
        require(other.kind==sec.kind and other.info==sec.info and other.size==sec.size,
                "different relocation section")
        for u,v in zip(a.reloc(i),b.reloc(i),strict=True):
            require(u.symbol==v.symbol and u.kind==v.kind,"relocation target or form changed")
            position=u.offset
            add=u.addend
            if sec.info==f.section:
                if position>=end:
                    position+=shift
                elif position>=f.value:
                    off=position-f.value
                    if off not in moves:
                        unknown["unmapped"]+=1
                    else:
                        position=moves[off]+g.value
            symbol=a.symbols[u.symbol]
            if symbol.section==f.section and symbol.info&15==3 and add>=end:
                add+=shift
            if u.offset!=v.offset:
                counters["offset"]+=1
            if u.addend!=v.addend:
                counters["addend"]+=1
            if position!=v.offset:
                unknown["offset"]+=1
            if add!=v.addend:
                unknown["addend"]+=1
    if unknown:
        gaps.append("unexplained relocation fields")
    return dict(changed=dict(counters),unknown=dict(unknown))


def symbol_model(a,b,f,g,gaps):
    end=f.value+f.size
    shift=g.size-f.size
    moved=changed=unknown=0
    for x,y in zip(a.symbols,b.symbols,strict=True):
        target=x
        if x.section==f.section:
            if x.value==f.value and x.size==f.size and x.info&15==2:
                target=x._replace(size=g.size)
                changed+=1
            elif x.value>=end:
                target=x._replace(value=x.value+shift)
                moved+=1
        unknown+=target!=y
    if unknown:
        gaps.append("unexplained symbol changes")
    return dict(moved=moved,resized=changed,unknown=unknown)


def text_model(a,b,f,g,gaps):
    left,right=a.payload(f.section),b.payload(g.section)
    require(f.value==g.value and f.section==g.section,"function moved")
    prefix=differences(left[:f.value],right[:g.value])
    u,v=left[f.value+f.size:],right[g.value+g.size:]
    tail=differences(u,v) if len(u)==len(v) else None
    n=min(len(u),len(v))
    if abs(len(u)-len(v))>0 and n:
        suffix=differences(u[-n:],v[-n:])
    else:
        suffix=None
    if prefix["bytes"] or tail is None or tail["bytes"]:
        gaps.append("other text changed")
    return dict(prefix=prefix,tail=tail,tail_delta=len(v)-len(u),section_delta=len(right)-len(left),
                end_aligned=suffix)


def extra(obj,other):
    summary={}
    for name in (EH,EXC):
        x,y=obj.payload(section(obj,name)),other.payload(section(other,name))
        summary[name.decode()]=differences(x,y) if len(x)==len(y) else dict(delta=len(y)-len(x))
    return summary


def fragments(old,new,change):
    x,y=p.one_body(old),p.one_body(new)
    require(x[:2]==y[:2] and x[3]==y[3] and digest(x[0])==change["symbol"]
            and digest(x[2])==change["old"] and digest(y[2])==change["new"],"different function")
    for data in (x,y):
        raw=data[2]
        require(raw.count(b".cfi_startproc")==raw.count(b".cfi_endproc")==1
                and raw.count(b".cfi_lsda")==1 and EXC in raw,"not one complete exception region")
    ops=[]
    def mnemonics(lines):
        return [t.decode() if re.fullmatch(rb"[a-z.0-9_]{1,24}",t) else "other"
                for line in lines for t in line.split()[:1]]
    a,b=x[2].splitlines(),y[2].splitlines()
    for kind,i,j,k,m in SequenceMatcher(None,a,b,autojunk=False).get_opcodes():
        if kind!="equal":
            ops.append([kind,i,j,k,m,mnemonics(a[i:j]),mnemonics(b[k:m])])
    return x[0],dict(prefix=len(x[1]),trailer=len(x[3]),line_changes=ops)


def run_pair(cache,work,rows,assemble):
    change,=rows["B"]["replay"]["changes"]
    a=p.previous_assembly(cache,"A",rows)
    b=p.previous_assembly(cache,"B",rows)
    old=a[change["start"]:change["end"]]
    new=b[change["trial_start"]:change["trial_end"]]
    name,report=fragments(old,new,change)
    report.update(function=digest(name),inner={},full={},checks={})
    gaps=[]
    full={}
    mini={}
    for k,src in (("A",a),("B",b)):
        raw,ns=assemble(work,k,src)
        require(digest(raw)==rows[k]["control"]["obj"],"failed control "+k)
        obj=elf.Object(raw)
        f=obj.function(name)
        require(obj.name(f.section)==TEXT,"not ordinary shared text")
        full[k]=(obj,f)
        report["full"][k]=dict(digest=digest(raw),value=f.value,size=f.size,
                               section=f.section,text_bytes=obj.sections[f.section].size,ns=ns)
    left,f=full["A"]
    right,g=full["B"]
    report.update(text=text_model(left,right,f,g,gaps),symbols=symbol_model(left,right,f,g,gaps),
                  annotation_changes=extra(left,right))
    # This is an observed comparison only. Reject annotation differences
    # outside the candidate's own FDE and LSDA even if the code matched.
    for k in "AB":
        try:
            report["full"][k]["frame"]=frame(*full[k])
        except ValueError as exc:
            gaps.append(k+" "+str(exc))
    for k,src in (("A",old),("B",new)):
        source=b"\t.text\n"+src+b'\n\t.section .note.GNU-stack,"",@progbits\n'
        try:
            raw,ns=assemble(work,"isolated"+k,source)
            obj=elf.Object(raw)
            h=obj.function(name)
            require(obj.name(h.section)==TEXT,"different isolated section")
            mini[k]=(obj,h)
            report["inner"][k]=dict(input=digest(src),obj=digest(raw),bytes=len(raw),ns=ns,
                                    size=h.size,value=h.value,inventory=obj.inventory())
            report["checks"][k]=compare_fragment(full[k],mini[k],gaps)
            report["checks"][k]["annotations"]=annotations(full[k],mini[k],gaps)
        except ValueError as exc:
            gaps.append(k+" "+str(exc))
    if set(mini)==set("AB"):
        try:
            moves=offsets(mini["A"],mini["B"])
            report["isolated_shifts"]=dict(Counter(str(v-k) for k,v in moves.items()))
            report["relocations"]=relocation_model(left,right,f,g,moves,gaps)
        except ValueError as exc:
            gaps.append(str(exc))
    if all("annotations" in report["checks"].get(k,{}) for k in "AB"):
        a,b=(report["checks"][k]["annotations"] for k in "AB")
        for name,pos,width in ((EH,"fde","length"),(EXC,"lsda","lsda_bytes")):
            data=left.payload(section(left,name))
            other=right.payload(section(right,name))
            start=a["full"][pos]
            size=a["full"]["length"] if name==EH else a[width]
            end=start+size
            if (start!=b["full"][pos] or size!=(b["full"]["length"] if name==EH else b[width])
                    or data[:start]!=other[:start] or data[end:]!=other[end:]):
                gaps.append("outside "+name.decode())
    report.update(gaps=sorted(set(gaps)),status="refused" if gaps else "checks passed")
    return report


def measure(archive,cache,docs):
    rows=p.v.verify(cache,p.r.versions(p.v.original(archive)),docs)
    profile=docs[0]["profile"]
    p.identity(profile)
    with TemporaryDirectory(prefix="asmcache-isolate-") as tmp:
        report=run_pair(cache,Path(tmp).resolve(),rows,p.assemble)
    return dict(format=1,scripts={k:p.r.sha_file(p.HERE/k) for k in ("probe.py","elf.py","isolate.py")},
                driver=profile["driver"],assembler=profile["assembler"],
                seals={k:rows[k]["seal"] for k in "AB"},report=report)


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("archive",type=Path)
    cli.add_argument("cache",type=Path)
    cli.add_argument("reports",type=Path,nargs="+")
    args=cli.parse_args()
    os.umask(0o077)
    try:
        result=measure(args.archive,args.cache,[json.loads(f.read_bytes()) for f in args.reports])
    except (ValueError,OSError,KeyError,TypeError,IndexError,SubprocessError) as exc:
        cli.exit(2,f"isolation check failed: {exc}\n")
    print(p.s.canonical(result).decode(),end="")
    if result["report"]["gaps"]:
        cli.exit(2,"Unexplained differences. See the JSON. No object was proposed.\n")
