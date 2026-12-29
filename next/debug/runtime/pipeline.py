# SPDX-License-Identifier: GPL-3.0-or-later
"""Overlap a resumed compiler and one assembler in an owned scratch directory."""
import os
import select
import signal
import stat
import subprocess
from tempfile import TemporaryFile
from time import monotonic, monotonic_ns

from driver import ENV, TIMEOUT, run
from routes import need
from planner import DEBUG
from workers import Branch

CHUNK=128*1024
CAP=192*1024*1024


def remaining(deadline):
    gap=deadline-monotonic()
    if gap<=0:
        raise TimeoutError("assembler overlap")
    return gap


def assembler(job,driver):
    flags=[a for a in job.flags if a=="-g0" or a in DEBUG]
    return [driver,*flags,"-x","assembler","-","-c","-o",job.obj]


def stop(proc):
    if proc.poll() is None:
        try:
            os.killpg(proc.pid,signal.SIGKILL)
        except ProcessLookupError:
            pass
    proc.wait()
    if not proc.stdin.closed:
        proc.stdin.close()


def transfer(session,fd,proc,period,deadline):
    """Read only flushed output. Accept no final bytes until the compiler has completed."""
    sent=bytearray()
    cc=session.proc.stdout.fileno()
    dest=proc.stdin.fileno()
    os.set_blocking(dest,False)
    code=None
    first=None
    premature=0
    polls=0
    part=b""
    index=0
    while True:
        if not part:
            part=os.pread(fd,CHUNK,len(sent))
            index=0
            if not part and code is not None:
                break
        timeout=remaining(deadline)
        ready,writable,_=select.select([cc] if code is None else [],[dest] if part else [],[],
                                       timeout if part else min(timeout,period))
        polls+=1
        if ready:
            code,rss,faults,user,system=session.receive(b"done",5)
            end=monotonic_ns()
            premature=len(sent)
            if code:
                return code,end,None,{}
        if writable:
            try:
                n=os.write(dest,memoryview(part)[index:])
            except BlockingIOError:
                continue
            if first is None:
                first=monotonic_ns()
            need(n>0 and n<=len(part)-index and len(sent)+n<=CAP,"output too large or short write")
            sent.extend(memoryview(part)[index:index+n])
            index+=n
            if index==len(part):
                part=b""
    proc.stdin.close()
    proc.wait(timeout=remaining(deadline))
    need(first is not None,"missing assembly")
    return code,end,sent,dict(first_ns=first,early_bytes=premature,polls=polls,maxrss_kib=rss,
                              minor_faults=faults,user_us=user,system_us=system)


def complete(fd,sent):
    """No assumption that assembly writes have been monotonic. Check the actual byte stream."""
    if os.fstat(fd).st_size!=len(sent):
        return False
    for start in range(0,len(sent),CHUNK):
        if os.pread(fd,CHUNK,start)!=sent[start:start+CHUNK]:
            return False
    return True


class Parser(Branch):
    """Honor ordered debug options and keep the two assembly boundaries separate."""
    editor_offset = None

    def promote(self, source, boundary):
        status = super().promote(source, boundary)
        if status["status"] == 0:
            # Branch.promote has checked the child's ready offset against
            # this length. It cannot write again before our next request.
            self.editor_offset = self.job.asm.stat().st_size
        return status

    def leave(self):
        self.editor_offset = None
        return super().leave()

    def compile(self):
        job = self.job
        if DEBUG.isdisjoint(job.flags):
            return super().compile()
        flags = [a for a in job.flags if a == "-g0" or a in DEBUG]
        job.reset()
        start = monotonic_ns()
        self.send(b"c")
        code, rss, faults, user, system = self.receive(b"done", 5)
        split = monotonic_ns()
        diagnostics = b""
        if not code:
            proc = run([self.driver, *flags, "-c", job.asm, "-o", job.obj], job.cwd)
            need(not proc.stdout, "unexpected assembler output")
            code = proc.returncode
            diagnostics = proc.stderr
        end = monotonic_ns()
        return job.result(code, self.prefix_diagnostics + self.diagnostics() + diagnostics, end-start,
                          frontend_ns=split-start, assemble_ns=end-split,
                          maxrss_kib=rss, minor_faults=faults, user_us=user, system_us=system)


def boundary(session, task):
    # A sibling switch regenerates the initial .file directive. It can
    # also change the length of that line. Never stream a sibling switch.
    if task.mode == "single":
        need(session.active is None and session.editor_offset is None
             and session.job.source == task.path, "wrong single-file state")
        return session.asm_offset
    need(task.mode == "nested" and session.active == task.path
         and session.editor_offset is not None, "inactive editor")
    return session.editor_offset


def compile_edit(session, task, period=0.004):
    job = session.job
    cut = boundary(session, task)
    need(type(session) is Parser and cut >= 0 and 0 < period <= 0.1
         and job.asm == job.out/"sample.s" and job.out.resolve() == job.out,
         "unexpected scratch path")
    job.reset()
    start=monotonic_ns()
    deadline=monotonic()+TIMEOUT
    with TemporaryFile() as err, TemporaryFile() as out, os.fdopen(
            os.open(job.asm,os.O_RDWR|os.O_NOFOLLOW),"r+b",buffering=0) as assembly:
        fd=assembly.fileno()
        info=os.fstat(fd)
        need(stat.S_ISREG(info.st_mode) and info.st_nlink==1 and
             cut<=min(CAP,info.st_size),"unexpected assembly")
        # Between requests the parent retains exactly this prefix.
        os.ftruncate(fd,cut)
        session.send(b"c")
        process=subprocess.Popen(assembler(job,session.driver),cwd=job.cwd,env=ENV,start_new_session=True,
                                 stdin=subprocess.PIPE,stdout=out,stderr=err,bufsize=0)
        try:
            rc,cc_end,sent,stats=transfer(session,fd,process,period,deadline)
        finally:
            stop(process)
        stopped=monotonic_ns()
        diag=session.prefix_diagnostics+session.diagnostics()
        if rc:
            job.obj.unlink(missing_ok=True)
            return job.result(rc,diag,stopped-start)
        need(not os.fstat(out.fileno()).st_size,"unexpected assembler output")
        err.seek(0)
        diag+=err.read()
        if process.returncode or diag:
            # The caller discards this product and runs the actual command
            # so the compiler can print diagnostics with original file names.
            job.obj.unlink(missing_ok=True)
            return job.result(process.returncode,diag,stopped-start)
        need(complete(fd,sent),"assembly changed during streaming")
        done=monotonic_ns()
        stats["first_ns"]-=start
        return job.result(0,diag,done-start,frontend_ns=cc_end-start,assemble_ns=done-cc_end,
                          compare_ns=done-stopped,bytes=len(sent),**stats)
