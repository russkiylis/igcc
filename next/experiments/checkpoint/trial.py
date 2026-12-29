#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Two changes to one real file. Always compare all finished objects to straight GCC."""
from argparse import ArgumentParser
from pathlib import Path
import shutil
from statistics import median
from tempfile import TemporaryDirectory
from time import monotonic_ns

import compose
from ranges import POISON,digest,join,predict,require,spans
from rebuild import TOOL,Session,build,compiler,edit,group,ordinary_assembly,prefixes,run,unpack
import gzip
import json
import re

SIDES=("ordinary","classic","rollback","mapped")
FILES=("checkpoint.inc","compose.py","ranges.py","trial.py","../functions/build","../functions/delta.cc",
       "../functions/rebuild.py","../functions/compare.py","../siblings/creator.py","../resume/driver.py")


def scripts():
    return {k:digest((compose.HERE/k).read_bytes()) for k in FILES}


def order(i):
    return [SIDES[(i+j)%4] for j in (0,1,3,2)]


def build_probe(root):
    top=root/"checkpoint"
    top.mkdir(mode=0o700)
    code=compose.source()
    (top/"delta.cc").write_bytes(code)
    shutil.copyfile(compose.ORIGINAL/"build",top/"build")
    out=top/"delta.so"
    p=run(["bash",top/"build",TOOL,out],root)
    require(p.returncode==0 and not p.stderr and out.is_file(),p.stderr[:1100])
    return out


class Trial:
    def __init__(self,job,original,plugin,previous):
        self.job=job
        self.original=original
        self.plugin=plugin
        self.functions=0
        self.known=[]
        self.classic=Session(TOOL,previous,job,allow_continue=True)
        self.tool=TOOL

    def invoke(self,kind,content):
        j=self.job
        j.write(content)
        if kind=="ordinary":
            ref=j.direct(TOOL).success()
            return ref,dict(ns=ref.elapsed)
        if kind=="classic":
            return self.classic.invoke("probe",content)
        require(kind in ("record","rollback","mapped"),"mode")
        root=j.out
        state,saved,notes,partial=[root/k for k in ("state","original.s","events","partial.s")]
        replay=kind!="record"
        require(bool(self.functions)==state.exists()==saved.exists()==replay,"state")
        j.reset()
        for p in (j.asm,notes,partial):
            p.unlink(missing_ok=True)
        start=monotonic_ns()
        through,lines=predict(self.known,self.original,content) if kind=="mapped" else (0,{})
        cmd=j.command(TOOL,assembly=True)
        verb="rollback" if replay else "record"
        options=[f"-fplugin={self.plugin}",f"-fplugin-arg-delta-{verb}={state}",
                 f"-fplugin-arg-delta-events={notes}"]
        if replay:
            options.append(f"-fplugin-arg-delta-through={through}")
        cmd[1:1]=options
        begin=monotonic_ns()
        p=run(cmd,j.cwd)
        split=monotonic_ns()
        require(not p.returncode and not p.stderr and not p.stdout and j.dep.is_file(),
                (kind,p.returncode,p.stderr[-800:]))
        entries=notes.read_text().splitlines()
        require(entries,"missing events")
        stats=dict(plan_ns=begin-start,through=through,lines=lines,frontend_ns=split-begin)
        if entries[0].startswith("continued "):
            key,num,why=entries[0].split(" ",2)
            require(replay and 1<=int(num)<=self.functions and len(entries) in (1,2),"unexpected fallback")
            stats.update(at=int(num),reason=why)
            if why=="rolled back":
                key,a,b,v=entries[1].split()
                require(key=="rollback" and int(a)==int(num)<int(b)<=self.functions and int(v)>0,"failed revert")
                stats.update(rejected=int(b),prefix=int(v))
            else:
                require(len(entries)==1 and why!="fork unavailable","unexpected continuation")
            require(POISON not in j.asm.read_bytes(),"partial output after fallback")
        else:
            done,n,k=entries.pop().split()
            n,k=int(n),int(k)
            require(done=="done" and n>0 and 0<=k<=32,"missing function count")
            if replay:
                token,i=entries.pop().split()
                require(n==self.functions and token=="checkpoint" and through<int(i)<=n
                        and len(entries)==k>0,"bad checkpoint boundary")
                events=[tuple(map(int,v.split())) for v in entries]
                j.asm.rename(partial)
                details=join(saved,partial,j.asm,events,int(i),n)
                stats.update(first_skipped=int(i),omitted=n-int(i)+1,changes=details)
            else:
                self.functions=self.classic.functions=n
                self.known=spans(entries,n,len(content.splitlines()))
                require(k==0,"unexpected edit")
                j.asm.rename(saved)
                stats.update(functions=n,spans=self.known,state_bytes=state.stat().st_size,
                             saved_bytes=saved.stat().st_size)
        asm=j.asm if replay else saved
        assemble=monotonic_ns()
        p=run([TOOL,"-c",asm,"-o",j.obj],j.cwd)
        end=monotonic_ns()
        require(not p.stdout and not p.stderr and not p.returncode,p.stderr[:500])
        stats.update(join_ns=assemble-split,assembly_ns=end-assemble,ns=end-start)
        return j.result(0,p.stderr,stats["ns"]).success(),stats


def compare(s,content,modes,check):
    result={"source":digest(content),"order":list(modes)}
    streams={}
    for k in modes:
        product,stats=s.invoke(k,content)
        print(k,f"{stats['ns']/1e9:.3f}",stats.get("reason",""),"through",stats.get("through"),
              "omitted",stats.get("omitted"),flush=True)
        require(not product.diagnostics,"unexpected warning")
        streams[k]=product
        result[k]={**stats,"output":product.signatures()}
        if check and k not in ("ordinary","classic"):
            dest=s.job.out/"original.s" if k=="record" else s.job.asm
            result[k]["assembly"]=ordinary_assembly(s,dest)
    for p in streams.values():
        p.check(streams["ordinary"])
    return result


def run_all(root,archive,full):
    plugin=build_probe(root)
    previous=build(root,TOOL)
    unpack(root,archive)
    jobs,meta=group(root,"lua")
    job,=(j for j in jobs if j.source.name=="settings.cpp")
    original=job.source.read_bytes()
    session=Trial(job,original,plugin,previous)
    doc=dict(format=1,full=full,compiler=compiler(TOOL),archive=prefixes.ARCHIVE_SHA,options=meta["options"],
             plugin=digest(plugin.read_bytes()),classic=digest(previous.read_bytes()),scripts=scripts(),
             generated=digest(compose.source()),jobs=1,pch=False,rounds=[])
    doc["base"]=compare(session,original,("ordinary","record"),True)
    both=edit(edit(original,"loop"),"value")
    print("source ranges",len(session.known),"planned",predict(session.known,original,both),flush=True)
    for i in range(4 if full else 1):
        row=compare(session,both,order(i),i==0)
        require(row["classic"].get("retry_ns",0)>0 and row["rollback"].get("reason")=="rolled back"
                and len(row["mapped"]["changes"])==2,"incorrect double edit")
        doc["rounds"].append(row)
    doc["after"]={}
    for tag in (("branch","string","loop","value") if full else ("loop",)):
        doc["after"][tag]=compare(session,edit(original,tag),("mapped","ordinary"),True)
    print("median",*(f"{m} {median(r[m]['ns'] for r in doc['rounds'])/1e9:.3f}" for m in SIDES),flush=True)
    return doc


def save(path,doc):
    raw=(json.dumps(doc,sort_keys=True,separators=(",",":"))+"\n").encode()
    require(not re.search(rb"/(work|tmp|Users|home|Volumes)/|ssh-ed25519|192\.168\.",raw),"private report")
    with path.open("xb") as f:
        f.write(gzip.compress(raw,mtime=0))


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("archive",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--full",action="store_true")
    args=p.parse_args()
    require(not args.output.exists(),"existing report")
    with TemporaryDirectory() as d:
        doc=run_all(Path(d).resolve(),args.archive.absolute(),args.full)
    save(args.output,doc)
