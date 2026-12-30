#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Attempt a new A -> B ELF from A plus two isolated loop frames. Always check the full result."""
from argparse import ArgumentParser
from collections import Counter
import json
import os
from pathlib import Path
import re
from struct import Struct
from subprocess import SubprocessError
from tempfile import TemporaryDirectory
from time import monotonic_ns as now

import elf
import isolate as iso
import probe as p
from boundary import digest,require

U64=Struct("<Q")
S64=Struct("<q")
S32=Struct("<i")
DISASM=Path("/usr/bin/objdump")
BRANCH=re.compile(rb"^\s*([0-9a-f]+):[ \t]+((?:[0-9a-f]{2}[ \t]+){2,7})"
                  rb"(callq?|jmpq?|leaq?)\s+")


def string_declarations(old,new,whole):
    """Retain verified string definitions referenced outside the original interval."""
    token=rb"(?<![\w.])\.LC[0-9]+(?![\w.])"
    names=re.findall(token,old)
    require(names==re.findall(token,new),"different literal references")
    declarations=[]
    for name in dict.fromkeys(names):
        label=b"\n"+name+b":\n"
        if label in b"\n"+old:
            continue
        require(whole is not None,"missing source of a literal")
        start=whole.find(label)
        require(start>=0 and whole.find(label,start+1)<0,"absent or duplicate literal")
        line_start=start+len(label)
        end=whole.find(b"\n",line_start)
        line=whole[line_start:end]
        require(0<len(line)<4096 and re.fullmatch(rb'\s*\.string\s+"[^"\\]*"',line),
                "unknown literal definition")
        declarations.append(name+b":\n"+line+b"\n")
    return b"\t.section .rodata\n"+b"".join(declarations) if declarations else b""


def input_file(raw):
    return b"\t.text\n"+raw+b'\n\t.section .note.GNU-stack,"",@progbits\n'


MARKER=b"__igcc_experiment_start_of_next_function"


def next_alignment(obj,f,whole):
    """Copy only an actual explicit alignment before the following function."""
    end=f.value+f.size
    following=[s for s in obj.symbols if s.section==f.section and s.value>=end and s.info&15==2]
    if not following or whole is None:
        return b"",0
    target=min(following,key=lambda s:s.value)
    if target.value-end>63:
        return b"",0
    token=b"\t.type\t"+target.name+b", @function\n"
    at=whole.find(token)
    if at<0:
        return b"",0
    prefix=whole[max(0,at-4096):at]
    match=re.search(rb"\n([ \t]+\.(align|p2align|balign)[ \t]+([0-9]+)\n)"
                    rb"(?:[ \t]+\.(?:weak|local|hidden|globl|protected)[ \t]+[^\n]+\n)*\Z",prefix)
    if match is None:
        return b"",0
    alignment=int(match[3])
    if match[2]==b"p2align":
        require(alignment<=6,"large text alignment")
        alignment=1<<alignment
    require(0<alignment<=64 and not alignment&(alignment-1)
            and ((end+alignment-1)&-alignment)==target.value,"unexplained text spacing")
    return b"\n\t.text\n"+match[1]+MARKER+b":\n",alignment


def padding(a,x,alignment,original,f):
    if not alignment:
        return b""
    marker=a.symbols[a.single(MARKER)]
    end=x.value+x.size
    require(marker.section==x.section and marker.value==((end+alignment-1)&-alignment)
            and x.value%alignment==f.value%alignment,"different alignment context")
    pad=a.payload(x.section)[end:marker.value]
    if original is not None:
        at=f.value+f.size
        require(original.payload(f.section)[at:at+len(pad)]==pad,"unexpected text padding")
    return pad


def mini(name,raw,assemble):
    data,ns=assemble(input_file(raw))
    obj=elf.Object(data)
    f=obj.function(name)
    require(obj.name(f.section)==iso.TEXT,"isolated text")
    return obj,f,ns


def symbol_position(value,f,delta):
    if value>=f.value+f.size:
        return value+delta
    require(value<=f.value,"reference inside modified function")
    return value


def local_refs(data,obj,f,delta,listing):
    """Limited direct call, jump and RIP-relative LEA support for x86-64.

    Check objdump's instruction boundaries against A, ignore relocated
    operands, and only allow an exact, known function entry as target.
    """
    text=obj.payload(f.section)
    section=obj.sections[f.section]
    entries={s.value for s in obj.symbols if s.section==f.section and s.info&15==2 and s.size}
    relocated={r.offset for r in iso.ordered(obj,f.section)}
    touched=set()
    counts=Counter()
    end=f.value+f.size
    for line in listing.splitlines():
        match=BRANCH.match(line)
        if not match:
            continue
        start=int(match[1],16)
        if f.value<=start<end:
            continue
        code=bytes.fromhex(match[2].decode("ascii"))
        n=len(code)
        pos=start+n
        op=match[3].rstrip(b"q")
        require(text[start:pos]==code,"disassembly disagrees with text")
        if any(at in relocated for at in range(start,pos)):
            continue
        if op in (b"call",b"jmp") and n==5 and code[0]==(0xe8 if op==b"call" else 0xe9):
            field=S32
        elif op==b"jmp" and n==2 and code[0]==0xeb:
            field=Struct("<b")
        elif (op==b"lea" and n==7 and code[0] in (0x48,0x4c)
              and code[1]==0x8d and (code[2]&0xc7)==5):
            field=S32
        else:
            continue
        disp=field.unpack_from(text,pos-field.size)[0]
        target=pos+disp
        if (start>=end)==(target>=end):
            continue
        require(target in entries and (target<=f.value or target>=end),
                "crossing reference to an interior or unknown entry")
        updated=disp+(delta if target>=end else -delta)
        offset=section.offset+pos-field.size
        bound=1<<(field.size*8-1)
        require(-bound<=updated<bound and offset not in touched,"crossing branch width or overlap")
        field.pack_into(data,offset,updated)
        touched.add(offset)
        counts[op.decode("ascii")]+=1
    return dict(counts)


def disassemble(path):
    result=p.r.run([DISASM,"-d","-j",".text",path],path.parent)
    require(not result.returncode and not result.stderr and b"Disassembly of section .text:" in result.stdout,
            "unavailable .text disassembly")
    return result.stdout


def literal(obj,ref):
    symbol=obj.symbols[ref.symbol]
    require(symbol.info&15==3 and not symbol.value and ref.kind==2
            and obj.name(symbol.section)==b".rodata","unsupported local reference")
    start=ref.addend+4
    data=obj.payload(symbol.section)
    end=data.find(b"\0",start)
    require(0<=start<end and end-start<4096,"literal range")
    return data[start:end]


def function_bytes(original,f,a,x,b,y,delta):
    require(f.size==x.size and x.value==y.value,"old function extent")
    original_code=iso.body(original,f)
    code=bytearray(iso.body(a,x))
    fresh=bytearray(iso.body(b,y))
    old={r.offset-f.value:r for r in original.inside(f)}
    require(len(old)==len(original.inside(f)),"overlapping full references")
    left,right=a.inside(x),b.inside(y)
    require(len(left)==len(right)>0,"different isolated references")
    moves={}
    resolved=0
    for u,v in zip(left,right,strict=True):
        name=a.symbols[u.symbol].name
        off=u.offset-x.value
        shifted=v.offset-y.value
        require(name==b.symbols[v.symbol].name and (u.kind,u.addend)==(v.kind,v.addend),
                "different isolated reference identity")
        if off in old:
            r=old[off]
            target=original.symbols[r.symbol]
            require(off not in moves,"duplicate code relocation")
            if name and target.info&15==3:
                # GNU as can bind a local function in a different section
                # through its section symbol and an adjusted addend.
                local=original.function(name)
                require(target.value==0 and local.info>>4==0 and local.section==target.section
                        and r.kind==2 and u.kind in (2,4) and r.addend==local.value+u.addend,
                        "unverified local section target")
            elif name:
                require((target.name,r.kind,r.addend)==(name,u.kind,u.addend),"full relocation identity")
            else:
                require(literal(original,r)==literal(a,u)==literal(b,v),"changed local literal")
            moves[off]=shifted
            continue
        # A local direct call has an unresolved PC-relative relocation only
        # when assembled apart from its local target. Confirm the A bytes first.
        target=original.function(name)
        require(target.section==f.section and target.info>>4==0 and u.kind in (2,4)
                and u.addend==-4 and 0<off<=len(code)-4 and 0<shifted<=len(fresh)-4
                and code[off-1]==fresh[shifted-1]==0xe8,"unrecognized local call")
        require(S32.unpack_from(code,off)[0]==S32.unpack_from(fresh,shifted)[0]==0,"call placeholder")
        S32.pack_into(code,off,target.value-(f.value+off+4))
        S32.pack_into(fresh,shifted,symbol_position(target.value,f,delta)-(f.value+shifted+4))
        resolved+=1
    require(moves.keys()==old.keys() and code==original_code,"isolated A does not match full A")
    return bytes(fresh),moves,resolved


def slice_relas(obj,sec,start,length):
    return [(r.offset-start,obj.symbols[r.symbol].name,r.kind,r.addend)
            for r in iso.ordered(obj,sec) if start<=r.offset<start+length]


def metadata(data,original,f,a,x,b,y):
    """Keep the original CIE and its back-pointer, requiring stable record widths."""
    full,fd,cie,lsda=iso.annotation(original,f)
    old,a_fd,a_cie,a_lsda=iso.annotation(a,x)
    new,b_fd,b_cie,b_lsda=iso.annotation(b,y)
    require(cie==a_cie==b_cie and old["lsda_field"]==full["lsda_field"]==new["lsda_field"],
            "CIE or LSDA field changed")
    # The final FDE can have four more zero bytes when the end of the
    # entire table has to be eight-byte aligned. Keep only the proven
    # common width. No nonzero CFI opcode is discarded.
    if len(a_fd)==len(b_fd)==len(fd)+4:
        for obj,meta,blob in ((a,old,a_fd),(b,new,b_fd)):
            end=meta["fde"]+len(blob)
            require(end==obj.sections[iso.section(obj,iso.EH)].size and end%8==0
                    and not any(blob[-4:]),"unsupported FDE tail")
        a_fd,b_fd=a_fd[:-4],b_fd[:-4]
    require(fd[8:]==a_fd[8:] and len(a_fd)==len(b_fd),"FDE extent or payload changed")
    require(len(a_lsda)==len(b_lsda)>0 and lsda.startswith(a_lsda),"LSDA extent or payload changed")
    for name,start,size in ((iso.EH,"cie",len(cie)),(iso.EXC,"lsda",len(a_lsda))):
        parts=[slice_relas(obj,iso.section(obj,name),desc[start],size)
               for obj,desc in ((original,full),(a,old),(b,new))]
        require(parts[0]==parts[1]==parts[2],"metadata reference mismatch")
    at=original.sections[iso.section(original,iso.EH)].offset+full["fde"]
    data[at+8:at+len(fd)]=b_fd[8:]
    at=original.sections[iso.section(original,iso.EXC)].offset+full["lsda"]
    data[at:at+len(a_lsda)]=b_lsda
    return dict(fde_bytes=len(fd),lsda_bytes=len(a_lsda))


def symbols(data,original,f,delta,body_delta):
    changed=moved=0
    table=original.sections[original.tab]
    for i,s in enumerate(original.symbols):
        if s.section!=f.section:
            continue
        at=table.offset+i*elf.SYMBOL.size
        if s.value==f.value and s.size==f.size and s.info&15==2:
            U64.pack_into(data,at+16,s.size+body_delta)
            changed+=1
        elif s.value>=f.value+f.size:
            U64.pack_into(data,at+8,s.value+delta)
            moved+=1
        else:
            require(s.value+s.size<=f.value,"overlapping symbol")
    require(changed>=1,"missing function symbol")
    return dict(moved=moved,resized=changed)


def relocations(data,original,f,delta,moves):
    offsets=adds=entries=0
    for i,s in enumerate(original.sections):
        if s.kind!=elf.SHT_RELA:
            continue
        for item in original.reloc(i):
            offset=item.offset
            addend=item.addend
            if s.info==f.section:
                if offset>=f.value+f.size:
                    offset+=delta
                elif offset>=f.value:
                    require(offset-f.value in moves,"unmapped reference")
                    offset=f.value+moves[offset-f.value]
            target=original.symbols[item.symbol]
            if target.section==f.section and target.info&15==3:
                require(target.value==0,"nonzero section symbol")
                addend=symbol_position(addend,f,delta)
            if offset!=item.offset:
                offsets+=1
                U64.pack_into(data,item.position,offset)
            if addend!=item.addend:
                adds+=1
                S64.pack_into(data,item.position+16,addend)
            entries+=int(offset!=item.offset or addend!=item.addend)
    return dict(offset=offsets,addend=adds,entries=entries)


def aligned(at,align):
    require(align>=0 and not align&(align-1),"non-power-of-two alignment")
    align=max(1,align)
    return (at+align-1)&-align


def layout(data,obj,f,replacement,delta):
    """Preserve physical order and require all old inter-section gaps to be zero padding."""
    sh=elf.HEADER.unpack_from(data)[6]
    text=obj.sections[f.section]
    cut=text.offset+text.size
    require(sh>=cut and sh+len(obj.sections)*elf.SECTION.size==len(data),"section table location")
    start=text.offset+f.value
    result=data[:start]
    result.extend(replacement)
    result.extend(data[start+len(replacement)-delta:cut])
    require(len(result)==cut+delta,"text size")
    following=[]
    for i,s in enumerate(obj.sections[1:],1):
        if i==f.section:
            U64.pack_into(data,sh+i*elf.SECTION.size+32,s.size+delta)
        elif s.offset>=cut:
            length=0 if s.kind==elf.NOBITS else s.size
            following.append((s.offset,length,i,s.align))
        else:
            require(s.offset+(0 if s.kind==elf.NOBITS else s.size)<=text.offset,
                    "overlapping text section")
    cursor=cut
    moved=0
    for off,size,i,align in sorted(following):
        require(off==aligned(cursor,align) and not any(data[cursor:off]) and off+size<=sh,
                "nonstandard section spacing")
        new=aligned(len(result),align)
        U64.pack_into(data,sh+i*elf.SECTION.size+24,new)
        moved+=off!=new
        if size:
            result.extend(bytes(new-len(result)))
            result.extend(data[off:off+size])
            cursor=off+size
    require(sh==aligned(cursor,8) and not any(data[cursor:sh]),"section table padding")
    new=aligned(len(result),8)
    U64.pack_into(result,40,new)
    result.extend(bytes(new-len(result)))
    result.extend(data[sh:])
    return bytes(result),moved


def proposal(base,old,new,change,build,listing=None,whole=None):
    name,_=iso.fragments(old,new,change)
    f=base.function(name)
    require(base.name(f.section)==iso.TEXT,"base function section")
    literals=string_declarations(old,new,whole)
    suffix,alignment=next_alignment(base,f,whole)
    a,x,na=mini(name,literals+b"\t.text\n"+old+suffix,lambda data:build("old",data))
    b,y,nb=mini(name,literals+b"\t.text\n"+new+suffix,lambda data:build("new",data))
    before=padding(a,x,alignment,base,f)
    after=padding(b,y,alignment,None,f)
    body_delta=y.size-x.size
    delta=body_delta+len(after)-len(before)
    code,moves,resolved=function_bytes(base,f,a,x,b,y,delta)
    result=bytearray(base.raw)
    crossed=local_refs(result,base,f,delta,listing) if listing is not None else None
    ann=metadata(result,base,f,a,x,b,y)
    sym=symbols(result,base,f,delta,body_delta)
    rel=relocations(result,base,f,delta,moves)
    result,moved=layout(result,base,f,code+after,delta)
    return result,dict(symbol=digest(name),body_delta=body_delta,text_delta=delta,metadata=ann,
                       alignment=alignment,padding=[len(before),len(after)],symbols=sym,crossed=crossed,
                       relocations=rel,moved_sections=moved,local_calls=resolved,
                       old_assemble_ns=na,new_assemble_ns=nb,literal_input_bytes=len(literals),
                       bytes=len(result),obj=digest(result))


def run_pair(cache,work,rows,assemble,local=False):
    old=p.previous_assembly(cache,"A",rows)
    new=p.previous_assembly(cache,"B",rows)
    change,=rows["B"]["replay"]["changes"]
    raw,ns=assemble(work,"A",old)
    require(digest(raw)==rows["A"]["control"]["obj"],"wrong A object")
    base=elf.Object(raw)
    begin=now()
    try:
        listing=None
        if local:
            path=work/"A"/"sample.o"
            require(p.r.sha_file(path)==digest(raw),"disassembly input changed")
            listing=disassemble(path)
        result,report=proposal(base,old[change["start"]:change["end"]],
                               new[change["trial_start"]:change["trial_end"]],change,
                               lambda tag,data:assemble(work,tag,data),listing,old)
        out=work/"candidate.bin"
        with out.open("xb") as stream:
            stream.write(result)
        require(out.read_bytes()==result,"candidate write")
    except ValueError as exc:
        return dict(status="refused",reason=str(exc),ns=now()-begin)
    report["ns"]=now()-begin
    # No new complete ELF bytes are available before this point.
    target,elapsed=assemble(work,"B",new)
    require(digest(target)==rows["B"]["control"]["obj"],"wrong B object")
    report.update(status="exact" if result==target else "mismatch",
                  base_assemble_ns=ns,control_assemble_ns=elapsed)
    if result!=target:
        report["comparison"]=elf.compare(elf.Object(result),elf.Object(target))
        if len(result)==len(target):
            report["mismatch"]=iso.differences(result,target)
    return report


def measure(archive,cache,docs,local=False):
    rows=p.v.verify(cache,p.r.versions(p.v.original(archive)),docs)
    p.identity(docs[0]["profile"])
    with TemporaryDirectory(prefix="asmcache-relayout-") as tmp:
        report=run_pair(cache,Path(tmp).resolve(),rows,p.assemble,local)
    return dict(format=1,scripts={k:p.r.sha_file(p.HERE/k)
                for k in ("probe.py","elf.py","isolate.py","relayout.py")},
                seals={k:rows[k]["seal"] for k in "AB"},report=report,
                objdump=p.r.sha_file(DISASM) if local else None)


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("archive",type=Path)
    cli.add_argument("cache",type=Path)
    cli.add_argument("reports",type=Path,nargs="+")
    cli.add_argument("--local-refs",action="store_true",help="check cross-function references using objdump")
    args=cli.parse_args()
    os.umask(0o077)
    try:
        result=measure(args.archive,args.cache,[json.loads(f.read_bytes()) for f in args.reports],
                       args.local_refs)
    except (ValueError,OSError,KeyError,TypeError,IndexError,SubprocessError) as exc:
        cli.exit(2,f"ELF relayout failed: {exc}\n")
    print(p.s.canonical(result).decode(),end="")
    if result["report"]["status"]!="exact":
        cli.exit(2,"No verified replacement. See the JSON.\n")
