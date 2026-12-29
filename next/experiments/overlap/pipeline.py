# SPDX-License-Identifier: GPL-3.0-or-later
"""Overlap one resumed compiler and one assembler in an owned scratch directory."""
import os
from pathlib import Path
import select
import signal
import stat
import subprocess
import sys
from tempfile import TemporaryFile
from time import monotonic, monotonic_ns

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"focus"))
from focus import DEBUG, SingleFile, need
from driver import ENV, TIMEOUT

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


def compile_one(session,period=0.004):
    # Strictly one original source. Never truncate a shared parser's or a user's file.
    job=session.job
    need(type(session) is SingleFile and session.active is None and session.asm_offset>=0
         and 0<period<=0.1 and job.asm==job.out/"sample.s" and job.out.resolve()==job.out,
         "single-source experiment")
    job.reset()
    start=monotonic_ns()
    deadline=monotonic()+TIMEOUT
    with TemporaryFile() as err, TemporaryFile() as out, os.fdopen(
            os.open(job.asm,os.O_RDWR|os.O_NOFOLLOW),"r+b",buffering=0) as assembly:
        fd=assembly.fileno()
        info=os.fstat(fd)
        need(stat.S_ISREG(info.st_mode) and info.st_nlink==1 and
             session.asm_offset<=min(CAP,info.st_size),"unexpected assembly")
        # Between requests the parent retains exactly this prefix.
        os.ftruncate(fd,session.asm_offset)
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
        need(process.returncode==0 and not os.fstat(out.fileno()).st_size,"unexpected assembler result")
        err.seek(0)
        diag+=err.read()
        need(not diag,"diagnostic during overlap")
        need(complete(fd,sent),"assembly changed during streaming")
        done=monotonic_ns()
        stats["first_ns"]-=start
        return job.result(0,diag,done-start,frontend_ns=cc_end-start,assemble_ns=stopped-cc_end,
                          compare_ns=done-stopped,bytes=len(sent),**stats)
