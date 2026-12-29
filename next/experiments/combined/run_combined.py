#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Two independent experiments, a reference and both together on one real C++ file."""
from argparse import ArgumentParser
from contextlib import ExitStack
from pathlib import Path
import shutil
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

import combined
from combined import HERE,compose
import trial as back
from trial import (TOOL,compiler,digest,edit,group,join,predict,prefixes,require,run,spans,unpack)
from driver import Parent,Job
sys.path[:0]=[str(HERE.parents[1]/k) for k in ("debug/runtime","launch")]
from editor import boundary

SIDES=("exp2","front","rear","both")
FILES=("run_combined.py","combined.py","begin.inc","../checkpoint/checkpoint.inc","../checkpoint/trial.py",
       "../checkpoint/ranges.py","../checkpoint/compose.py","../functions/build","../functions/delta.cc",
       "../functions/compare.py","../functions/rebuild.py","../siblings/creator.py","../resume/driver.py",
       "../../debug/runtime/editor.py","../../lab/cxx")


def scripts():
    return {name:digest((HERE/name).read_bytes()) for name in FILES}


def order(i):
    return [SIDES[(i+j)%4] for j in (0,1,3,2)]


def plugin(root):
    folder=root/"dual"
    folder.mkdir(mode=0o700)
    binary=folder/"delta.so"
    (folder/"delta.cc").write_bytes(combined.source())
    shutil.copyfile(compose.ORIGINAL/"build",folder/"build")
    p=run(["bash",folder/"build",TOOL,binary],root)
    require(not p.returncode and not p.stderr and binary.is_file(),p.stderr[-900:])
    return binary


class Live:
    def __init__(self,job,original,parser):
        self.job,self.original,self.parser=job,original,parser
        self.known=[]
        self.functions=0

    def invoke(self,content):
        j=self.job
        notes,plan,state,saved,assembled=[j.out/k for k in ("events","plan","state","base.s","whole.s")]
        replay=bool(self.known)
        require(replay==state.exists()==saved.exists() and content[:j.cut]==self.original[:j.cut],"inputs")
        j.write(content)
        j.reset()
        notes.unlink(missing_ok=True)
        assembled.unlink(missing_ok=True)
        start=monotonic_ns()
        through,lines=predict(self.known,self.original,content) if replay else (0,{})
        plan.write_bytes(("M%d\n"%through).encode() if replay else b"R0\n")
        launch=monotonic_ns()
        require(self.parser.proc.stdin.write(b"c")==1,"request")
        code,rss,faults,user,system=self.parser.receive(b"done",5)
        done=monotonic_ns()
        messages=self.parser.diagnostics()
        require(not code and not messages and j.dep.is_file() and notes.is_file(),(code,messages[:500]))
        stats=dict(plan_ns=launch-start,frontend_ns=done-launch,maxrss_kib=rss,faults=faults,
                   through=through,lines=lines,user_us=user,system_us=system)
        entries=notes.read_text().splitlines()
        require(entries,"empty record")
        asm=j.asm
        if entries[0].startswith("continued "):
            key,number,reason=entries[0].split(" ",2)
            require(replay and len(entries)==1 and 1<=int(number)<=self.functions and
                    reason!="fork unavailable" and back.POISON not in asm.read_bytes(),"unsafe fallback")
            stats.update(at=int(number),reason=reason)
        else:
            label,n,k=entries.pop().split()
            n,k=int(n),int(k)
            require(label=="done" and n>0 and 0<=k<=32,"output count")
            if not replay:
                require(k==0 and back.POISON not in asm.read_bytes(),"record")
                self.known=spans(entries,n,len(content.splitlines()))
                self.functions=n
                # The parser parent keeps its descriptor open. Renaming or
                # replacing sample.s would disconnect the next compiler child.
                shutil.copyfile(j.asm,saved)
                stats.update(functions=n,spans=self.known,state_bytes=state.stat().st_size,
                             saved_bytes=saved.stat().st_size)
            else:
                token,i=entries.pop().split()
                i=int(i)
                require(token=="checkpoint" and n==self.functions and through<i<=n
                        and len(entries)==k>0,"incorrect checkpoint")
                events=[tuple(map(int,v.split())) for v in entries]
                changes=join(saved,j.asm,assembled,events,i,n)
                asm=assembled
                stats.update(first_skipped=i,omitted=n-i+1,changes=changes)
        begin=monotonic_ns()
        p=run([TOOL,"-c",asm,"-o",j.obj],j.cwd)
        end=monotonic_ns()
        require(not p.returncode and not p.stdout and not p.stderr,p.stderr[-500:])
        stats.update(join_ns=begin-done,assembly_ns=end-begin,ns=end-start)
        return j.result(0,messages,stats["ns"]).success(),stats,asm


def run_all(root,archive,tool,full):
    dual=plugin(root)
    first=back.build_probe(root)
    unpack(root,archive)
    jobs,meta=group(root,"lua")
    original_job,=(j for j in jobs if j.source.name=="settings.cpp")
    original=original_job.source.read_bytes()
    cut=boundary(original)
    plans={}
    for name in SIDES:
        out=root/name
        out.mkdir(mode=0o700)
        flags=list(original_job.flags)
        if name=="both":
            flags.extend([f"-fplugin={dual}"]+[f"-fplugin-arg-delta-{k}={out/v}" for k,v in
                          (("input","state"),("events","events"),("plan","plan"))])
        plans[name]=Job(original_job.cwd,original_job.source,out,flags,cut,original_job.target)
    doc=dict(format=1,full=full,scripts=scripts(),archive=prefixes.ARCHIVE_SHA,options=meta["options"],
             gcc=compiler(TOOL),lab=compiler(tool),generated=digest(combined.source()),
             plugin=digest(dual.read_bytes()),rear=digest(first.read_bytes()),prefix=digest(original[:cut]),
             cut=cut,parents={},rounds=[],after={},pch=False)
    rear=back.Trial(plans["rear"],original,first,None)
    parents={}
    def one(side,content,record):
        j=plans[side]
        if side=="both":
            return live.invoke(content)
        if side=="rear":
            obj,t=rear.invoke("record" if record else "mapped",content)
            return obj,t,j.out/"original.s" if record else j.asm
        j.write(content)
        if side=="front":
            p=parents[side].compile().success()
            return p,dict(ns=p.elapsed,**p.detail),j.asm
        obj=j.direct(TOOL).success()
        return obj,dict(ns=obj.elapsed),None

    def compare(content,seq,record=False,check=False):
        row=dict(source=digest(content),order=list(seq))
        values={}
        paths=[]
        for side in seq:
            out,stats,path=one(side,content,record)
            require(not out.diagnostics,"unexpected diagnostics")
            print(side,f"{stats['ns']/1e9:.4f}",stats.get("reason",""),stats.get("omitted",""),flush=True)
            values[side]=out
            row[side]=dict(output=out.signatures(),**stats)
            if path:
                paths.append(path)
        for obj in values.values():
            obj.check(values["exp2"])
        # Read all assembly and hash bytes outside the timer. On the first
        # encounter of a source also compare to an unmodified direct -S run.
        require(len(paths)==3,"three assembly files")
        key=digest(paths[0].read_bytes())
        require(all(digest(path.read_bytes())==key for path in paths[1:]),"assembly mismatch")
        row["assembly"]=key
        if check:
            row["direct"]=back.ordinary_assembly(rear,paths[0])
            require(row["direct"]==key,"direct assembly")
        return row

    with ExitStack() as stack:
        for side in ("front","both"):
            plans[side].write(original)
            p=stack.enter_context(Parent(plans[side],tool))
            require(not p.prefix_diagnostics,p.prefix_diagnostics[-500:])
            parents[side]=p
            doc["parents"][side]=dict(setup_ns=p.setup_ns,rss_kib=p.rss_kib,tokens=p.tokens)
            print(side,"tokens",p.tokens,"setup",round(p.setup_ns/1e9,4),flush=True)
        live=Live(plans["both"],original,parents["both"])
        doc["base"]=compare(original,SIDES,True,True)
        require(live.known==rear.known and live.functions==rear.functions,"function spans")
        both=edit(edit(original,"loop"),"value")
        for i in range(4 if full else 1):
            row=compare(both,order(i),check=i==0)
            require(row["rear"]["changes"]==row["both"]["changes"] and len(row["both"]["changes"])==2,
                    "expected two replacements")
            doc["rounds"].append(row)
        if full:
            for i,tag in enumerate(("loop","value","branch","string")):
                doc["after"][tag]=compare(edit(original,tag),order(i),check=True)
    print("medians",*(f"{side} {median(r[side]['ns'] for r in doc['rounds'])/1e9:.4f}" for side in SIDES))
    return doc


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    for name in ("archive","tool","report"):
        cli.add_argument(name,type=Path)
    cli.add_argument("--full",action="store_true")
    args=cli.parse_args()
    require(not args.report.exists(),"report exists")
    with TemporaryDirectory() as d:
        doc=run_all(Path(d).resolve(),args.archive.resolve(),args.tool.resolve(),args.full)
    back.save(args.report,doc)
