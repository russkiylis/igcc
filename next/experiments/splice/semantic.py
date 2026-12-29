# SPDX-License-Identifier: GPL-3.0-or-later
"""Reconcile syntax and typed GCC observations. Only for pinned, fully checked test inputs."""
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from time import monotonic_ns
import shutil
import sys

from observe_stages import HERE,TOOL,digest,require,run
from tokens import CODES,changed_code,edits
sys.path.insert(0,str(HERE.parent/"checkpoint"))
from ranges import join
from driver import Job,Parent


@dataclass(frozen=True)
class Input:
    key: tuple
    code: str
    decl: int
    word: str


def single(values,label):
    require(len(values)==1,("expected one",label,len(values)))
    return values[0]


def facts(path):
    result=defaultdict(list)
    for row in path.read_text().splitlines():
        uid,line,col,code,decl,word=row.split()
        key=tuple(map(int,(uid,line,col)))
        require(min(key)>0 and int(decl)>=0,"invalid node")
        result[key[1:]].append(Input(key,code,int(decl),word))
    return result


def boundaries(path):
    events=defaultdict(list)
    pos={}
    rows=path.read_text().splitlines()
    begin=rows.pop(0).split()
    end=rows.pop().split()
    require(begin[0]=="C" and len(begin)==7 and end[0]=="E" and len(end)==2,"incomplete source map")
    codes=dict(zip(CODES.values(),map(int,begin[1:]),strict=True))
    require(len(set(codes.values()))==6 and min(codes.values())>0,"comparison codes")
    n=int(end[1])
    for row in rows:
        if row.startswith("G "):
            _,uid,line,col,index,decl,code,num=row.split()
            key=tuple(map(int,(uid,line,col)))
            require(int(decl)>0 or codes[code]==int(num),"predicate code mismatch")
            events[key].append((int(index),int(decl),code))
        else:
            tag,i,a,b=row.split()
            i,a,b=int(i),int(a),int(b)
            require(tag=="F" and 1<=i<=n and 0<=a<b and i not in pos,"function offset")
            pos[i]=(a,b)
    require({v[0] for rows in events.values() for v in rows}==set(pos),"missing offsets")
    return codes,events,pos,n


def patch(edit,old,new,lowering,codes):
    index,decl,code=lowering
    require(old.key==new.key and decl==old.decl and old.key[1:]==(edit.line,edit.column),"different locus")
    if edit.kind=="compare":
        require(old.code==CODES[edit.before] and new.code==CODES[edit.after] and not (old.decl or new.decl),
                "C++ predicate")
        change=changed_code(old.code,new.code,code)
        return (*old.key,index,0,0,codes[code],codes[change])
    require(edit.kind=="member" and old.code==new.code=="return_expr" and code=="var_decl"
            and old.decl and new.decl and old.decl!=new.decl and
            (old.word.encode(),new.word.encode())==(edit.before,edit.after),"C++ static value")
    return (*old.key,index,old.decl,new.decl,0,0)


def write(path,rows):
    with path.open("x") as out:
        out.write(str(len(rows))+"\n")
        for r in rows:
            out.write(" ".join(map(str,r))+"\n")


def launch(j,plugin,root,which):
    flags=[f"-fplugin={plugin}",f"-fplugin-arg-delta-{which}={root}",*j.flags]
    cloned=Job(j.cwd,j.source,j.out,flags,j.cut,j.target)
    cloned.asm=root/("state.s" if which=="base" else "inspect.s")
    cloned.dep=root/("state.d" if which=="base" else "inspect.d")
    return cloned


class Snapshot:
    """One paused post-IPA compiler. All paths are unique to a temporary benchmark."""
    def __init__(self,root,job,plugin,original):
        self.root,self.job,self.plugin,self.original=root,job,plugin,original
        self.control=launch(job,plugin,root,"base")
        self.inspect=launch(job,plugin,root,"probe")
        self.saved=root/"original.s"
        self.request=root/"request"
        self.result=root/"result"
        self.delta=root/"delta"
        self.parent=Parent(self.control,TOOL)
        self.tool=TOOL

    def run_child(self,code):
        p=self.parent
        p.proc.stdin.write(code)
        status,rss,faults=p.receive(b"done",3)
        messages=p.diagnostics()
        require(status==0 and not messages and rss>0 and faults>0,(status,messages[:480]))
        return dict(rss_kib=rss,faults=faults)

    def assemble(self,start,parts):
        j=self.job
        mark=monotonic_ns()
        r=run([TOOL,"-c",j.asm,"-o",j.obj],j.cwd)
        end=monotonic_ns()
        require(not r.stderr and not r.stdout and not r.returncode,r.stderr[:520])
        parts.update(ns=end-start,assembly_ns=end-mark)
        return j.result(0,r.stderr,end-start).success(),parts

    def initial(self):
        j=self.job
        j.write(self.original)
        j.reset()
        start=monotonic_ns()
        p=self.parent.__enter__()
        require(not p.prefix_diagnostics,p.prefix_diagnostics[:480])
        parts=dict(setup_ns=p.setup_ns,parent_rss_kib=p.rss_kib)
        mark=monotonic_ns()
        parts.update(self.run_child(b"b"))
        parts["worker_ns"]=monotonic_ns()-mark
        self.before=facts(self.root/"facts")
        self.codes,self.events,self.pos,self.n=boundaries(self.root/"offsets")
        parts.update(functions=self.n,locations=len(self.events),bodies=len(self.pos))
        # The parent retains the descriptor and the initial preamble. Never
        # replace this file. All subsequent fragments must have the same prefix.
        self.preamble=p.asm_offset
        shutil.copyfile(self.control.asm,self.saved)
        shutil.copyfile(self.control.dep,j.dep)
        shutil.copyfile(self.saved,j.asm)
        parts.update(preamble=self.preamble,bytes=self.saved.stat().st_size)
        return self.assemble(start,parts)

    def select(self,changes):
        chosen=[]
        for edit in changes:
            source=single(self.before[edit.line,edit.column],"original typed expression")
            lower=single(self.events[source.key],"original GIMPLE statement")
            chosen.append((edit,source,lower))
        return chosen

    def rebuild(self,src):
        j=self.job
        j.write(src)
        j.reset()
        start=monotonic_ns()
        chosen=self.select(edits(self.original,src))
        write(self.request,[x[1].key for x in chosen])
        mark=monotonic_ns()
        p=run(self.inspect.command(TOOL,assembly=True),j.cwd)
        parsed=monotonic_ns()
        require(not p.stderr and not p.stdout and not p.returncode and self.result.is_file(),
                ("semantic probe",p.returncode,p.stderr[:640]))
        typed=facts(self.result)
        require(len(typed)==len(chosen),"changed expression count")
        requests=[patch(e,old,single(typed[old.key[1:]],"edited expression"),g,self.codes)
                  for e,old,g in chosen]
        self.request.unlink()
        self.result.unlink()
        write(self.request,requests)
        plan=monotonic_ns()
        parts=self.run_child(b"e")
        stop=monotonic_ns()
        changed=[]
        for row in self.delta.read_text().splitlines():
            f,i,a,b=row.split()
            i,a,b=int(i),int(a),int(b)
            require(f=="F" and i in self.pos and self.preamble<=a<b,"invalid body")
            changed.append((i,*self.pos[i],a,b))
        require([v[0] for v in changed]==sorted({r[3] for r in requests}),"missing changed function")
        through=changed[-1][0]
        j.asm.unlink(missing_ok=True)
        details=join(self.saved,self.control.asm,j.asm,changed,through+1,self.n)
        # The controlled input has fixed dependencies. Compare this exact
        # assumption with a fresh .d including every project and system header.
        shutil.copyfile(self.control.dep,j.dep)
        self.delta.unlink()
        self.request.unlink()
        parts.update(through=through,changes=details,parse_ns=parsed-mark,
                     plan_ns=mark-start+plan-parsed,worker_ns=stop-plan,join_ns=monotonic_ns()-stop,
                     lines=[q[1] for q in requests])
        return self.assemble(start,parts)
