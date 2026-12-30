#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Re-assemble the three saved streams and separately test one narrow B -> C change."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import re
import shutil
from subprocess import SubprocessError
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns as now

import elf

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
import run_cache as r
import snapshot as s
import verify_cache as v
from boundary import ENV,LIMIT,TOOL,compiler,digest,require
from rebuild import one_body

DEFAULT=b"_ZN5Utils8TriState7DefaultE"
ENABLED=b"_ZN5Utils8TriState7EnabledE"
DISABLED=b"_ZN5Utils8TriState8DisabledE"
TARGETS=(DEFAULT,ENABLED,DISABLED)
LOAD=re.compile(rb"[ \t]*(?:mov[ql]|leaq)[ \t]+("+b"|".join(TARGETS)
                +rb")(?:@GOTPCREL)?\(%rip\),[ \t]*%[er][a-z0-9]+[ \t]*")
PCREL={2,9,41,42}


def assemble(work,tag,source):
    directory=work/tag
    directory.mkdir()
    asm,obj=directory/"sample.s",directory/"sample.o"
    asm.write_bytes(source)
    start=now()
    p=r.run([TOOL,"-c",asm,"-o",obj],directory)
    elapsed=now()-start
    require(not p.returncode and not p.stderr and not p.stdout,"unexpected assembler status or diagnostics")
    require(0<obj.stat().st_size<LIMIT,"invalid object size")
    return obj.read_bytes(),elapsed


def loads(body):
    result=[]
    for line in body.splitlines():
        if any(symbol in line for symbol in TARGETS):
            match=LOAD.fullmatch(line)
            require(match is not None,"unsupported TriState instruction")
            result.append((match[1],line))
    return result


def instructions(old,new,change):
    left=one_body(old)
    right=one_body(new)
    require(left[:2]==right[:2] and left[3]==right[3] and digest(left[0])==change["symbol"]
            and digest(left[2])==change["old"] and digest(right[2])==change["new"],
            "changed context, symbol or body")
    before,after=loads(left[2]),loads(right[2])
    require(1<len(before)==len(after)<=32,"not a bounded set of TriState loads")
    edits=[i for i,(u,w) in enumerate(zip(before,after,strict=True)) if u!=w]
    require(len(edits)==1,"more or fewer than one changed load")
    i=edits[0]
    offset=[m.start() for m in re.finditer(b"|".join(TARGETS),left[2])][i]
    require(before[i][0]==DEFAULT and after[i][0]==ENABLED and any(k==ENABLED for k,_ in before)
            and left[2][:offset]+ENABLED+left[2][offset+len(DEFAULT):]==right[2],
            "edit is not the isolated return change")
    return left[0],before,after,i


def snippets(items):
    pieces=[b"\t.text\n"]
    for i,(_,line) in enumerate(items):
        label=b"probe_%d"%i
        pieces.extend((b"\t.type "+label+b", @function\n",label+b":\n",line+b"\n",
                       b"\t.size "+label+b", .-"+label+b"\n"))
    pieces.append(b'\t.section .note.GNU-stack,"",@progbits\n')
    return b"".join(pieces)


def trace(mini,items):
    """Use the same assembler to check exact instruction widths and relocation fields."""
    out=[]
    for i,(target,_) in enumerate(items):
        f=mini.function(b"probe_%d"%i)
        refs=mini.inside(f)
        require(len(refs)==1 and mini.symbols[refs[0].symbol].name==target,"ambiguous fragment")
        rel=refs[0]
        require(rel.kind in PCREL and rel.addend==-4 and rel.offset+4==f.value+f.size,
                "unsupported relocation form")
        start=mini.sections[f.section].offset+f.value
        out.append((mini.raw[start:start+f.size],rel.offset-f.value,rel.kind,rel.addend))
    return out


def proposal(base,old,new,change,build):
    """No C object is available here. Strictly one symbol index in one existing RELA."""
    start=now()
    name,before,after,k=instructions(old,new,change)
    function=base.function(name)
    expected=[base.single(n) for n,_ in before]
    to=base.single(ENABLED)
    for i in set(expected):
        symbol=base.symbols[i]
        require(symbol.section==0 and symbol.info>>4==1 and symbol.info&15 in (0,1)
                and symbol.value==symbol.size==0,"unexpected linked object")
    require(base.symbols[to][1:]==base.symbols[expected[k]][1:],"different symbol attributes")
    refs=base.inside(function)
    relevant=[item for item in refs if base.symbols[item.symbol].name in TARGETS]
    require([item.symbol for item in relevant]==expected,"ELF references do not follow the source loads")
    items=before+[after[k]]
    fragment=snippets(items)
    prep=now()
    mini,assemble_ns=build(fragment)
    samples=trace(elf.Object(mini),items)
    require(samples[k]==samples[-1],"replacement requires different instruction bytes or RELA form")
    section_start=base.sections[function.section].offset
    end=function.value
    for item,(code,relative,kind,addend) in zip(relevant,samples[:-1],strict=True):
        off=item.offset-relative
        require(end<=off and off+len(code)<=function.value+function.size
                and item.kind==kind and item.addend==addend
                and base.raw[section_start+off:section_start+off+len(code)]==code,
                "fragment does not match original load or relocation")
        require(sum(off<=r.offset<off+len(code) for r in refs)==1,"overlapping relocation")
        end=off+len(code)
    chosen=relevant[k]
    # ELF64 r_info is 8 bytes after r_offset. On LE the symbol occupies its high word.
    field=chosen.position+12
    require(elf.U32.unpack_from(base.raw,field)[0]==expected[k] and to!=expected[k],"symbol index")
    result=bytearray(base.raw)
    elf.U32.pack_into(result,field,to)
    result=bytes(result)
    return result,dict(function=digest(name),loads=len(before),changed_load=k,
                       kind=chosen.kind,addend=chosen.addend,field_offset=field,
                       reference_offset=chosen.offset-function.value,from_symbol=expected[k],
                       to_symbol=to,fragment_bytes=len(fragment),fragment_object_bytes=len(mini),
                       prepare_ns=prep-start,fragment_assemble_ns=assemble_ns,
                       proposed_sha256=digest(result))


def previous_assembly(cache,k,rows):
    data=s.read(cache/k/"assembly.bin")
    require(digest(data)==rows[k]["control_asm"],"assembly changed since verification")
    return data


def controls(cache,work,rows,build):
    """Freeze the candidate before assembling the independent reference C."""
    refs={}
    controls={}
    attempt={}
    candidate=None
    for k in "ABC":
        source=previous_assembly(cache,k,rows)
        if k=="C":
            start=now()
            try:
                require(len(rows[k]["replay"]["changes"])==1,"expected one C change")
                c=rows[k]["replay"]["changes"][0]
                oldbody=baseline[c["start"]:c["end"]]
                newbody=source[c["trial_start"]:c["trial_end"]]
                candidate,attempt=proposal(refs["B"],oldbody,newbody,c,
                                           lambda data:build(work,"sample",data))
                out=work/"candidate.bin"
                with out.open("xb") as dst:
                    dst.write(candidate)
                require(out.read_bytes()==candidate,"candidate write failed")
                attempt.update(status="frozen",indexed_ns=controls["B"]["index_ns"],ns=now()-start)
            except ValueError as exc:
                candidate=None
                attempt=dict(status="refused",reason=str(exc),ns=now()-start)
            del baseline
        raw,elapsed=build(work,k,source)
        require(digest(raw)==rows[k]["control"]["obj"],f"{k}: control.obj mismatch")
        start=now()
        obj=elf.Object(raw)
        indexed=now()-start
        controls[k]=dict(**obj.inventory(),source=rows[k]["source"],seal=rows[k]["seal"],
                         asm=digest(source),obj=digest(raw),assemble_ns=elapsed,index_ns=indexed)
        refs[k]=obj
        if k=="B":
            baseline=source
        del source
    if candidate is not None:
        attempt["status"]="exact" if candidate==refs["C"].raw else "mismatch"
    changes={x+y:elf.compare(refs[x],refs[y]) for x,y in ("AB","BC","AC")}
    return dict(controls=controls,changes=changes,trial=attempt)


def identity(profile):
    require(profile["compiler"]==compiler(TOOL) and profile["driver"]==r.sha_file(TOOL)
            and profile["environment"]==digest(s.canonical(ENV)),"different compiler or environment")
    q=r.run([TOOL,"-print-prog-name=as"],Path.cwd())
    path=shutil.which(q.stdout.decode().strip(),path=ENV["PATH"])
    require(not q.returncode and not q.stderr and path and r.sha_file(Path(path))==profile["assembler"],
            "different assembler")


def measure(archive,cache,docs):
    rows=v.verify(cache,r.versions(v.original(archive)),docs)
    profile=docs[0]["profile"]
    identity(profile)
    with TemporaryDirectory(prefix="asmcache-objects-") as tmp:
        results=controls(cache,Path(tmp).resolve(),rows,assemble)
    return dict(format=1,driver=profile["driver"],assembler=profile["assembler"],
                scripts={k:r.sha_file(HERE/k) for k in ("probe.py","elf.py")},**results)


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("archive",type=Path)
    cli.add_argument("cache",type=Path)
    cli.add_argument("reports",type=Path,nargs="+")
    args=cli.parse_args()
    os.umask(0o077)
    try:
        result=measure(args.archive,args.cache,[json.loads(p.read_bytes()) for p in args.reports])
    except (ValueError,OSError,KeyError,TypeError,SubprocessError,IndexError) as exc:
        cli.exit(2,f"ELF controls refused: {exc}\n")
    print(s.canonical(result).decode(),end="")
    if result["trial"]["status"]!="exact":
        cli.exit(2,"B to C probe did not produce a verified candidate. See the JSON comparison.\n")
