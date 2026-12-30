#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Disk-only experiment with a shared header and isolated Qt Creator commands.

Every candidate is compared with an independent full compilation, including
after closure of all compiler processes. No output is installed into a build.
"""
from argparse import ArgumentParser
from pathlib import Path
import direct
import json
import os
import shutil
import subprocess
import sys
from time import monotonic_ns as clock

from store import digest, canonical, need, save, load, read
HERE=Path(__file__).resolve().parent
FILES=("commands/changestatecommand.cpp","commands/debugoutputcommand.cpp",
       "container/instancecontainer.cpp","container/imagecontainer.cpp")
VALUES=(311,317,421,597,311)
GNU=Path("/usr/lib/igcc/toolchains/16/bin/g++")
TRIPLE="x86_64-linux-gnu"


def configuration(value):
    return ("#pragma once\n#if ACTIVE_CHANNEL\n"
            f"static constexpr int amount = {value};\n"
            "#else\nstatic constexpr int amount = 101;\n#endif\n").encode()


def prepare(src,root):
    need(not root.exists() and not root.is_symlink(),"use a new output directory")
    root.mkdir(mode=0o700)
    sub=root/"build"
    sub.mkdir(mode=0o700)
    (sub/".igcc-regions").mkdir(mode=0o700)
    (root/"src").mkdir()
    for d in ("commands","container","interfaces","types"):
        for p in (src/d).iterdir():
            need(p.is_file() and not p.is_symlink(),"expected Qt source file")
        shutil.copytree(src/d,root/"src"/d)
    file=root/"src"/FILES[0]
    original=file.read_bytes()
    before=b"    return m_stateInstanceId;"
    need(original.count(before)==1,"expected Qt state command")
    modified=original.replace(before,b"    return m_stateInstanceId + amount;")
    file.write_bytes(modified)
    return modified


class Tool:
    def __init__(self,reference,trial,sysroot,private,fast=False):
        self.fast=fast
        self.cross=sysroot is not None
        self.env=dict(PATH="/usr/bin:/bin",LC_ALL="C",SOURCE_DATE_EPOCH="1750000000")
        self.ref=reference
        self.trial=trial
        self.flags=["-std=gnu++20","-O0","-g","-fPIC","-frandom-seed=regions","-Werror=date-time",
                    "-DQT_CORE_LIB","-DQT_GUI_LIB","-fdiagnostics-color=never"]
        if self.cross:
            gcc=sysroot/"usr/lib/igcc/toolchains/16/lib/gcc"/TRIPLE/"16/include"
            base=sysroot/"usr/include"
            std=gcc/"c++"
            self.flags+=["-nostdinc","-D_GNU_SOURCE","-quiet","-Wno-attributes"]
            self.flags+=["-isystem"+str(d) for d in (std,std/TRIPLE,std/"backward",gcc,base/TRIPLE,base)]
        else:
            base=Path("/usr/include")
        qt=base/TRIPLE/"qt6"
        extra=(private/"usr/include"/TRIPLE/"qt6" if private else qt)/"QtCore/6.8.2"
        self.flags+=["-I../src/"+d for d in ("commands","container","types","interfaces")]
        self.flags+=["-isystem"+str(d) for d in (qt,qt/"QtCore",qt/"QtGui",extra,extra/"QtCore")]
        self.identities={role:digest(read(image,512<<20)[0]) for role,image in
                         (("base",self.ref),("trace",self.trial))}
        if not self.cross:
            # A driver script may select a different private cc1plus with -B.
            for name,image in (("base",self.ref),("trace",self.trial)):
                path=subprocess.check_output([image,"-print-prog-name=cc1plus"],env=self.env,
                                             text=True).strip()
                self.identities[name+"_cc1plus"]=digest(read(Path(path).resolve(),512<<20)[0])
            need(self.identities["base_cc1plus"]!=self.identities["trace_cc1plus"],
                 "expected a separately built frontend")
        self.source=Path("../src/local_setting.h")
        self.folder=Path(".igcc-regions")
        self.output=Path("file.s" if self.cross else "file.o")

    def command(self,i,base,pre=False):
        image=self.ref if base else self.trial
        flags=[*self.flags,"-DACTIVE_CHANNEL="+str(int(i==0)),"-include",str(self.source)]
        opt=["-E"] if pre else []
        dep=["-MD","file.d","-MT","file.o"]
        if not self.cross:
            opt=opt or ["-c"]
            dep=["-MD","-MF","file.d","-MT","file.o"]
        return [str(image),*flags,*dep,*opt,"../src/"+FILES[i],"-o","file.ii" if pre else self.output.name]

    def compile(self,i,base,pre=False):
        command=self.command(i,base,pre)
        env=self.env.copy()
        instrument=not pre and not base
        trace=Path("events")
        if instrument:
            trace.unlink(missing_ok=True)
            env["IGCC_EXPERIMENT_REGIONS"]=str(trace)
            if self.fast:
                Path("search").unlink(missing_ok=True)
                env["IGCC_EXPERIMENT_SEARCH"]="search"
        out=Path("file.ii") if pre else self.output
        # These files are local to a newly created private trial directory.
        for p in (out,Path("file.d")):
            p.unlink(missing_ok=True)
        begin=clock()
        run=subprocess.run(command,capture_output=True,env=env,timeout=300)
        elapsed=clock()-begin
        need(not run.returncode and not run.stdout and not run.stderr,
             (FILES[i],run.returncode,run.stderr[:850]))
        product=read(out,512<<20)[0]
        dep=read(Path("file.d"))[0]
        need(len(product)>100,"missing compiler output")
        events=read(trace)[0] if instrument else None
        return elapsed,product,dep,events

    def candidate(self,i):
        begin=clock()
        key=digest(canonical([str(Path.cwd()),self.command(i,False),self.env,self.identities]))
        if self.fast:
            key=digest(canonical([key,digest(read(Path("../src")/FILES[i])[0])]))
            prep=0
            hit=direct.get(self.folder,key,self.source)
            why,product,dep=hit or ("miss",None,None)
        else:
            prep,pre,dep,_=self.compile(i,False,True)
            why,product=load(self.folder,key,pre,dep,self.source)
        full=0
        if product is None:
            full,product,actual,events=self.compile(i,False)
            if self.fast:
                dep=actual
                direct.put(self.folder,key,dep,self.source,events,read(Path("search"))[0],product)
            else:
                need(actual==dep,"preprocessor dependencies differed")
                save(self.folder,key,pre,dep,self.source,events,product)
        else:
            self.output.write_bytes(product)
            Path("file.d").write_bytes(dep)
        elapsed=clock()-begin
        return dict(ns=elapsed,pre=prep,full=full,decision=why),product,dep

    def compare(self,i,base_first):
        if base_first:
            ref=self.compile(i,True)
        row,product,dep=self.candidate(i)
        need(self.output.read_bytes()==product and Path("file.d").read_bytes()==dep,"restored bytes")
        if not base_first:
            ref=self.compile(i,True)
        ns,orig,dependencies,_=ref
        need((product,dep)==(orig,dependencies),"incorrect candidate")
        return dict(row,base=ns,first=base_first,output=digest(product),deps=digest(dep))


def run(tool,src,extra):
    results=[]
    for version,val in enumerate(VALUES):
        tool.source.write_bytes(configuration(val))
        row=[tool.compare(i,(i+version)%2==0) for i in range(len(FILES))]
        decisions=["miss" if not version or not i and version!=len(VALUES)-1
                   else "exact" if version==len(VALUES)-1 else "skipped"
                   for i in range(len(FILES))]
        need([e["decision"] for e in row]==decisions,("unexpected decisions",row))
        results.append(row)
        print(val,*[s["decision"] for s in row],
              *[round(sum(s[k] for s in row)/1e9,3) for k in ("base","ns")],flush=True)
    edit=[]
    target=Path("../src")/FILES[0]
    for k in (3,5,3):
        target.write_bytes(src.replace(b" + amount;",f" + amount + {k};".encode()))
        edit.append(tool.compare(0,k==5))
    need([x["decision"] for x in edit]==["miss","miss","exact"],"new body classified as hit")
    need(len(set(x["output"] for x in edit))==2 and edit[0]["output"]==edit[-1]["output"],
         "unchanged source result")
    for i in range(len(FILES)):
        values=[r[i]["output"] for r in results]
        need(len(set(values))==(4 if i==0 else 1) and values[0]==values[-1],
             "active input must change exactly one result")
    size=sum(p.stat().st_size for p in tool.folder.rglob("*") if p.is_file())
    count=sum(1 for p in tool.folder.iterdir() if p.is_dir())
    need(count==9,"version count")
    scripts={n:digest((HERE/n).read_bytes()) for n in
             ("probe.mk","regions.inc","lookups.inc","generate.py","store.py","direct.py","trial.py")}
    commands={n:dict(
        base=digest(canonical([tool.command(i,True),tool.env])),
        trial=digest(canonical([tool.command(i,False),tool.env])),
        pre=None if tool.fast else digest(canonical([tool.command(i,False,True),tool.env])))
        for i,n in enumerate(FILES)}
    return dict(schema=2,direct=tool.fast,commands=commands,cwd=digest(os.fsencode(Path.cwd())),
                kind="assembly" if tool.cross else "object",images=tool.identities,
                inputs=extra,cache_bytes=size,entries=count,rows=results,edits=edit,scripts=scripts)


def main():
    p=ArgumentParser()
    p.add_argument("control",type=Path)
    p.add_argument("trial",type=Path)
    p.add_argument("source",type=Path)
    p.add_argument("folder",type=Path)
    p.add_argument("result",type=Path)
    p.add_argument("--direct",action="store_true")
    p.add_argument("--sysroot",type=Path)
    p.add_argument("--private",type=Path)
    a=p.parse_args()
    need(not a.result.exists(),"report exists")
    control,trial,root,output=[x.resolve() for x in (a.control,a.trial,a.folder,a.result)]
    private=a.private.resolve() if a.private else None
    sysroot=a.sysroot.resolve() if a.sysroot else None
    source=a.source.resolve()
    extra={n:digest(read(source/n)[0]) for n in FILES}
    src=prepare(source,root)
    os.chdir(root/"build")
    tool=Tool(control,trial,sysroot,private,a.direct)
    data=run(tool,src,extra)
    with output.open("x") as f:
        json.dump(data,f,sort_keys=True,indent=2)
        f.write("\n")
    print(data["kind"],data["entries"],data["cache_bytes"])


if __name__=="__main__":
    main()
