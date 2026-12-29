# SPDX-License-Identifier: GPL-3.0-or-later
"""Two controlled processes: early C++ confirmation overlaps a private speculative compile."""
from concurrent.futures import ThreadPoolExecutor
import shutil
from time import monotonic_ns

from predict import agreement,predict
from semantic import Snapshot,edits,facts,join,launch,require,run,TOOL,write


class Concurrent(Snapshot):
    def __init__(self,root,job,plugin,original):
        super().__init__(root,job,plugin,original)
        self.independent=root/"independent"
        self.independent.mkdir()
        self.confirm=launch(self.job,self.plugin,self.independent,"probe")

    def confirm_with_cpp(self,keys):
        folder=self.independent
        start=monotonic_ns()
        write(folder/"request",keys)
        cmd=self.confirm.command(TOOL,assembly=True)
        p=run(cmd,self.job.cwd)
        require(not p.stderr and not p.stdout and not p.returncode,("semantic probe",p.returncode,p.stderr[:440]))
        typed=facts(folder/"result")
        for k in ("request","result"):
            (folder/k).unlink()
        return typed,start,monotonic_ns()

    def expand(self,requests,start):
        write(self.request,requests)
        mark=monotonic_ns()
        data=self.run_child(b"e")
        end=monotonic_ns()
        frames=[]
        for row in self.delta.read_text().splitlines():
            tag,i,a,b=row.split()
            i,a,b=int(i),int(a),int(b)
            require(tag=="F" and i in self.pos and self.preamble<=a<b,"partial function")
            frames.append((i,*self.pos[i],a,b))
        require([t[0] for t in frames]==sorted({e[3] for e in requests}),"missing functions")
        through=frames[-1][0]
        j=self.job
        j.asm.unlink(missing_ok=True)
        changes=join(self.saved,self.control.asm,j.asm,frames,through+1,self.n)
        shutil.copyfile(self.control.dep,j.dep)
        self.delta.unlink()
        self.request.unlink()
        data.update(through=through,changes=changes,lines=[r[1] for r in requests],
                    plan_ns=mark-start,worker_ns=end-mark,join_ns=monotonic_ns()-end)
        return data

    def overlap(self,src):
        j=self.job
        j.write(src)
        j.reset()
        start=monotonic_ns()
        chosen=self.select(edits(self.original,src))
        expected,requests=predict(self,chosen)
        try:
            # No output in this harness can leave the private test directory.
            # Even a matching typed probe still requires the full GCC reference.
            with ThreadPoolExecutor(max_workers=1) as worker:
                pending=worker.submit(self.confirm_with_cpp,[x[1].key for x in chosen])
                data=self.expand(requests,start)
                before=monotonic_ns()
                p=run([TOOL,"-c",j.asm,"-o",j.obj],j.cwd)
                done=monotonic_ns()
                require(not p.stderr and not p.stdout and not p.returncode,p.stderr[:420])
                typed,a,b=pending.result()
                agreement(typed,expected)
        except BaseException:
            for path in (j.obj,j.dep,j.asm):
                path.unlink(missing_ok=True)
            raise
        elapsed=monotonic_ns()-start
        data.update(ns=elapsed,parse_ns=b-a,parse_start=a-start,assembly_start=before-start,assembly_ns=done-before,
                    overlap_ns=max(0,min(done,b)-max(before,a)))
        return j.result(0,p.stderr,elapsed).success(),data
