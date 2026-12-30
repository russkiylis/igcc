#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Small ELF64 COMDAT control. No linking, execution, or modification of the saved probe."""
from argparse import ArgumentParser
from collections import Counter
import gzip
from dataclasses import asdict,dataclass
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE=Path(__file__).resolve().parent
OBJ=HERE.parent/"objects"
SAVED=HERE/"results/clang.json.gz"
sys.path.insert(0,str(OBJ))
import elf
import probe as p

CLANG=shutil.which("clang++")
TRIPLE="x86_64-linux-gnu"
CC=[CLANG,"--target="+TRIPLE]
KEYS=(11,22,33,44,55)
PATTERN=re.compile(rb"^\t\.type\t(_Z6chooseILi([0-9]+)EEii),[ \t]*@function\n.*?"
                   rb"^\t\.size\t\1,[^\n]*\n",re.M|re.S)
PROFILES={"base":["-O0","-g0"],"debug":["-O0","-g","-gdwarf-5"],
          "debug4":["-O0","-g","-gdwarf-4"],"release":["-O2","-DNDEBUG"],
          "reldeb":["-O2","-g","-gdwarf-5","-DNDEBUG"]}


@dataclass(frozen=True)
class Case:
    variant:str
    profile:str="base"
    key:int=33
    options:tuple=()


def cases():
    for variant in ("dense","sparse","calls"):
        for profile in ("base","debug","release"):
            for pos in (11,33,55):
                yield Case(variant,profile,pos)
    for profile in ("debug4","reldeb"):
        yield Case("dense",profile)
    for variant in ("first","first-seen","drop","drop-seen","missing","twice",
                    "neighbor","single","n2-seen","n31","n32","n33"):
        yield Case(variant,options=("-fno-addrsig",))
    for variant in ("weak","hidden","mixed"):
        yield Case(variant)
    yield Case("sparse",options=("-fno-pic","-fno-pie"))
    yield Case("dense",options=("-ffunction-sections","-fdata-sections"))
    yield Case("hidden","release")
    yield Case("hoist","release")
    yield Case("dense","release",options=("-fno-jump-tables",))


def source(case,edited):
    kind=case.variant
    use="Enabled" if edited else "Default"
    target=f"T::{use}.n"
    refs=["Enabled","Disabled","Default",use]
    if kind.startswith("first"):
        refs=[use,"Disabled","Enabled","Default"]
    elif kind.startswith("drop"):
        refs=["Enabled","Disabled","Enabled",use]
    elif kind=="missing":
        refs=["Disabled","Disabled","Default",use]
    elif kind=="twice":
        refs=["Enabled","Disabled",use,use]
    tests=(1,67,4099) if kind=="sparse" else (1,2,3)
    out=[f"    if (v=={n}) return T::{ref}.n + {k};" for n,ref,k in zip(tests,refs[:3],(13,5,33))]
    out.append(f"    return T::{refs[-1]}.n + 42;")
    if kind=="single":
        out=[f"    return {target} + v;"]
    if kind in ("n2-seen","n31","n32","n33"):
        n=int(kind[1:].split("-")[0])
        out=["    int z=v;"]
        out.extend("    z += T::"+refs[j%3]+".n;" for j in range(n-1))
        out.append(f"    return z + {target};")
    before="    return T::Default.n + T::Enabled.n;" if kind.endswith("-seen") else "    return v * I;"
    extra=8 if kind=="neighbor" and edited else 7
    cls='__attribute__((visibility("hidden")))' if kind=="hidden" else ""
    attr={'weak':' __attribute__((weak))','mixed':' __attribute__((visibility("hidden")))'}.get(kind,"")
    lines=[f'namespace Utils {{ struct {cls} TriState {{',
           '    int n;',f'    static const TriState Enabled{attr};',
           '    static const TriState Disabled, Default;', '}; }',
           'using T = Utils::TriState;',
           'template<int I> __attribute__((noinline)) int choose(int v) {',
           f'  if constexpr (I == {case.key}) {{',*out,
           '  } else if constexpr (I == 11) {',before,
           f'  }} else return v * I + {extra};','}',
           *(f'template int choose<{k}>(int);' for k in KEYS)]
    if kind in ("calls","hoist"):
        names=("one","two","three","last")
        refs=(["Disabled","Enabled","Default",use] if kind=="calls" else refs)
        changed=[f"    if (v=={n}) return {fn}(T::{ref}.n);" for n,fn,ref in
                 zip((1,67,4099),names,refs)]
        changed.append(f"    return last(T::{refs[-1]}.n);")
        at=lines.index(out[0])
        lines[at:at+len(out)]=changed
        lines[lines.index(before)]="    return nearby(v*I) + scale;"
        lines[lines.index("  } else return v * I + 7;")]="  } else return nearby(v*I) + scale + 7;"
        lines[:0]=["extern const int scale;",*(f"extern int {n}(int);" for n in (*names,"nearby"))]
    return ("\n".join(lines)+"\n").encode()


def run(tmp,args,stdin=None):
    proc=subprocess.run([*CC,*args],cwd=tmp,input=stdin,capture_output=True,timeout=15)
    if proc.returncode or proc.stderr:
        raise RuntimeError((args,proc.stderr[:600]))
    return proc.stdout


def emit(tmp,case,edited):
    flags=["-std=c++17","-fPIC","-fno-verbose-asm","-fdebug-compilation-dir=.",
           *PROFILES[case.profile],*case.options]
    (tmp/"sample.cpp").write_bytes(source(case,edited))
    asm=run(tmp,[*flags,"-S","sample.cpp","-o","-"])
    run(tmp,[*flags,"-c","sample.cpp","-o","native.o"])
    direct=(tmp/"native.o").read_bytes()
    (tmp/"sample.s").write_bytes(asm)
    dw=[n for n in flags if n.startswith("-gdwarf-")]
    run(tmp,[*dw,"-fdebug-compilation-dir=.","-c","sample.s","-o","stream.o"])
    obj=elf.Object((tmp/"stream.o").read_bytes())
    functions={int(m[2]):m for m in PATTERN.finditer(asm)}
    p.require(set(functions)==set(KEYS),"expected five template instances")
    native=elf.Object(direct)
    for candidate in (obj,native):
        check_groups(candidate,functions)
    return asm,functions[case.key],obj,native


def check_groups(obj,functions):
    groups={}
    for i,s in enumerate(obj.sections):
        if s.kind==elf.GROUP:
            words=tuple(x[0] for x in struct.iter_unpack("<I",obj.payload(i)))
            p.require(words[0]==1,"group must be COMDAT")
            groups[obj.symbols[s.info].name]=words[1:]
    for m in functions.values():
        f=obj.function(m[1])
        p.require(f.section in groups[m[1]] and obj.sections[f.section].flags&0x200,"group owner")
    p.require(len(groups)==5,"group count")


def body(m):
    # Clang omits the space expected by the GCC parser. Only the descriptor changes.
    return m[0].replace(b",@function",b", @function",1)


def payload_changes(a,b):
    names=[]
    if len(a.sections)!=len(b.sections):
        names.append("(section count)")
    for i in range(1,min(len(a.sections),len(b.sections))):
        if a.name(i)!=b.name(i):
            names.append("(index "+str(i)+")")
        elif a.payload(i)!=b.payload(i):
            names.append(a.name(i).decode("ascii"))
    return names


def debug_checksum(u,v,x,y):
    checksum=rb'\.file\s+0\s+[^\n]+md5 0x([a-f0-9]{32})'
    a,b=re.search(checksum,u),re.search(checksum,v)
    if not a or not b:
        return None
    old,new=(bytes.fromhex(m[1].decode()) for m in (a,b))
    def line(obj):
        sec,=[i for i in range(len(obj.sections)) if obj.name(i)==b".debug_line"]
        return obj.payload(sec)
    code=line(x)
    return old!=new and code.count(old)==1 and code.replace(old,new)==line(y)


def order(obj):
    return [obj.name(i).decode() for i in range(len(obj.sections))
            if obj.name(i) in (b".debug_line",b".debug_frame",b".eh_frame")]


def action(tmp,case):
    a,u,x,direct=emit(tmp,case,False)
    b,v,y,control=emit(tmp,case,True)
    p.require(u[1]==v[1],"symbol changed")
    left,right=body(u),body(v)
    p.require(left!=right,"unchanged assembly body")
    d,e=direct.raw,control.raw
    # Model only the existing proposal. The candidate never receives the new ELF.
    change=dict(symbol=p.digest(u[1]),old=p.digest(left),new=p.digest(right))
    result=dict(case=asdict(case),sources=[p.digest(source(case,f)) for f in (False,True)],
                controls=[x.raw==d,y.raw==e],
                outside_equal=(a[:u.start()],a[u.end():])==(b[:v.start()],b[v.end():]),
                sizes=[len(x.raw),len(y.raw)],groups=x.inventory()["groups"],section=x.function(u[1]).section,
                old_asm=p.digest(a),new_asm=p.digest(b),old_obj=p.digest(x.raw),new_obj=p.digest(y.raw),
                old_direct=p.digest(d),new_direct=p.digest(e),control_changes=payload_changes(x,y),
                direct_changes=payload_changes(direct,control),stream_order=order(x),direct_order=order(direct),
                file_checksum_only_line=debug_checksum(a,b,direct,control),
                references=sum(bool(p.LOAD.fullmatch(line)) for line in left.splitlines()))
    cached={}
    def mini(data):
        if data in cached:
            return cached[data]
        run(tmp,["-c","-x","assembler","-","-o","load.o"],data)
        cached[data]=(tmp/"load.o").read_bytes(),0
        return cached[data]
    try:
        candidate,t=p.proposal(x,left,right,change,mini)
        candidate_elf=elf.Object(candidate)
        i=t["changed_load"]
        prior=p.loads(left)[:i]
        earlier=[m[1] for line in a[:u.start()].splitlines() if (m:=p.LOAD.fullmatch(line))]
        earlier.extend(name for name,_ in prior)
        seen=all(k in earlier for k in (p.DEFAULT,p.ENABLED))
        result.update(status="exact" if candidate==y.raw else "mismatch",both_earlier=seen,
                      field=t["field_offset"],relocation=t["kind"],old_index=t["from_symbol"],
                      new_index=t["to_symbol"],different_sections=payload_changes(candidate_elf,y),
                      proposed=t["proposed_sha256"])
    except ValueError as exc:
        result.update(status="refused",reason=str(exc))
    try:
        candidate,stats=p.proposal(direct,left,right,change,mini)
        result.update(direct_status="exact" if candidate==e else "mismatch",
                      direct_different_sections=payload_changes(elf.Object(candidate),control),
                      direct_proposed=stats["proposed_sha256"])
    except ValueError as exc:
        result.update(direct_status="refused",direct_reason=str(exc))
    result["strict"]=bool(result.get("both_earlier") and result["outside_equal"]
                          and all(result["controls"]))
    return result


def inputs():
    return dict(format=1,target=TRIPLE,probe=p.digest((OBJ/"probe.py").read_bytes()),
                elf=p.digest((OBJ/"elf.py").read_bytes()),script=p.digest(Path(__file__).read_bytes()),
                profiles=PROFILES)


def verify(doc):
    p.require(all(p.s.canonical(doc[k])==p.s.canonical(v) for k,v in inputs().items()),"changed inputs")
    rows=doc["rows"]
    for case,r in zip(cases(),rows,strict=True):
        p.require(p.s.canonical(r["case"])==p.s.canonical(asdict(case))
                  and type(r["groups"]) is int and r["groups"]==len(KEYS)
                  and r["sources"]==[p.digest(source(case,f)) for f in (False,True)],"different case")
        agree=[r[k+"_direct"]==r[k+"_obj"] for k in ("old","new")]
        p.require(p.s.canonical(r["controls"])==p.s.canonical(agree)
                  and all(p.s.sha(r[x+"_"+y]) for x in ("old","new") for y in ("direct","asm","obj")),
                  "different controls")
        for name in ("","direct_"):
            target=r["new_direct" if name else "new_obj"]
            key=name+"proposed"
            status=r[name+"status"]
            if status=="refused":
                p.require(r[name+"reason"] and key not in r,"unexpected proposal")
            else:
                p.require(p.s.sha(r[key]) and status==("exact" if r[key]==target else "mismatch")
                          and bool(r[name+"different_sections"])==(status=="mismatch"),"outcome")
        if r["status"]!="refused":
            p.require(2<=r["references"]<=32 and r["relocation"] in p.PCREL
                      and r["old_index"]!=r["new_index"] and 0<r["field"]<r["sizes"][0],"field")
        p.require(r["strict"] is bool(r.get("both_earlier") and r["outside_equal"] and all(agree)),
                  "wrong earlier-reference filter")
    print(doc["compiler"],TRIPLE)
    for label,subset in (("All",rows),("Equal controls",[r for r in rows if all(r["controls"])]),
                         ("With extra checks",[r for r in rows if r["strict"]])):
        print(label,len(subset),dict(Counter(r["status"] for r in subset)))
    print("Direct C++ objects",dict(Counter(r["direct_status"] for r in rows)))


def execute(output):
    p.require(CLANG and not output.exists(),"need clang++ and an unused output path")
    with TemporaryDirectory() as directory:
        rows=[action(Path(directory),c) for c in cases()]
    version=subprocess.check_output([CLANG,"--version"]).decode().splitlines()[0]
    report=dict(**inputs(),compiler=version,rows=rows)
    verify(report)
    raw=p.s.canonical(report)
    with output.open("xb") as f:
        f.write(gzip.compress(raw,mtime=0))
    print("Uncompressed SHA-256",p.digest(raw))


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--run",type=Path,metavar="NEW.json.gz",help="compile all 49 cases")
    args=cli.parse_args()
    try:
        if args.run is not None:
            execute(args.run)
        else:
            with gzip.open(SAVED,"rb") as src:
                raw=src.read((1<<20)+1)
            pin=(SAVED.parent/"clang.sha256").read_text().strip()
            p.require(len(raw)<=1<<20 and p.digest(raw)==pin,"report digest")
            verify(json.loads(raw))
    except (ValueError,KeyError,OSError,TypeError,RuntimeError,EOFError,subprocess.SubprocessError) as exc:
        cli.exit(2,f"matrix refused: {exc}\n")
