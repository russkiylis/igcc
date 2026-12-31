#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Replay both edits directly against a sealed A. Never record a new generation."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
from subprocess import SubprocessError
from time import monotonic_ns as now

import run_cache as r
from boundary import LIMIT,POISON,TOOL,digest,join,lines,predict,require
from snapshot import canonical,checked,load,private


def tail(base,partial,stats):
    """Check even discarded output, omitting only the guard and modeled frames."""
    start=stats["new_cut"]
    require(partial.count(POISON)==1 and partial.index(POISON)>=start,"partial guard")
    marker=partial.index(POISON)
    actual=partial[start:marker]+partial[marker+len(POISON):]
    i=stats["first_skipped"]-1
    index=base.index
    require(0<=i<len(index) and index[i][0]==stats["old_cut"],"tail offset")
    saved=memoryview(base.assembly)
    expected=sha256()
    pos=pieces=0
    bad=None
    for j in range(i,len(index)):
        a=index[j][1]
        b=index[j+1][0] if j+1<len(index) else len(saved)
        part=saved[a:b]
        if not part:
            continue
        expected.update(part)
        sample=actual[pos:pos+len(part)]
        if bad is None and part!=sample:
            k=next((k for k,(x,y) in enumerate(zip(part,sample)) if x!=y),len(sample))
            bad=dict(after_function=j+1,projected_offset=pos+k,anchor_offset=a+k)
        pos+=len(part)
        pieces+=1
    if bad is None and len(actual)!=pos:
        bad=dict(after_function=len(index),projected_offset=pos,anchor_offset=len(saved))
    return dict(equal=bad is None,pieces=pieces,expected_bytes=pos,actual_bytes=len(actual),
                expected=expected.hexdigest(),actual=digest(actual),first_difference=bad,
                before_guard=marker-start,after_guard=len(partial)-marker-len(POISON))


def replay(job,plugin,base,state,through,*,compile_asm=None):
    r.reset(job)
    events=job.out/"events"
    require(not events.exists() and state.is_file(),"replay files")
    cmd=job.command(TOOL,assembly=True)
    # The pinned plugin opens rollback input with "rb". No state copy or writer.
    cmd[1:1]=[f"-fplugin={plugin}",f"-fplugin-arg-delta-rollback={state}",
              f"-fplugin-arg-delta-events={events}",f"-fplugin-arg-delta-through={through}"]
    start=now()
    p=(r.run if compile_asm is None else compile_asm)(cmd,job.cwd)
    compiled=now()
    require(not p.returncode and not p.stderr and not p.stdout and job.dep.is_file(),
            ("partial compilation failed",p.returncode,p.stderr[:400]))
    require(0<job.asm.stat().st_size<LIMIT and 0<events.stat().st_size<16<<20,"partial streams")
    partial=job.asm.read_bytes()
    data=events.read_bytes()
    first=lines(data)[0]
    require(not first.startswith("continued "),("GCC declined reuse",first[:140]))
    assembly,stats=join(base.assembly,partial,base.index,data,through)
    discarded=tail(base,partial,stats)
    job.asm.rename(job.out/"poisoned.bin")
    with job.asm.open("xb") as asm:
        asm.write(assembly)
    assembled=now()
    p=r.run([TOOL,"-c",job.asm,"-o",job.obj],job.cwd)
    end=now()
    require(not p.returncode and not p.stderr and not p.stdout,("assembler",p.stderr[:300]))
    candidate=job.result(0,b"",end-start).success()
    stats.update(compile_ns=compiled-start,prepare_ns=assembled-compiled,assemble_ns=end-assembled,
                 ns=end-start,partial_bytes=len(partial),discarded=discarded)
    return candidate,assembly,stats


def run(archive,cache,compare=None):
    private(cache)
    work=cache/"work"
    work.mkdir(mode=0o700)
    try:
        plugin=r.build(work)
        r.unpack(work,archive)
        jobs,meta=r.group(work,"lua")
        job,=(j for j in jobs if j.source==work/"ide"/r.INPUT)
        inputs=r.versions(job.source.read_bytes())
        profile=r.profile(job,meta,plugin)
        start=now()
        job.write(inputs["C"])
        names,headers=r.headers(job)
        context=digest(canonical(dict(profile=profile,headers=headers)))
        scanned=now()
        base=load(cache,"A",context,inputs["A"],None)
        state=cache/"A/state.bin"
        original_stat=state.lstat()
        through,mapped=predict(base.spans,inputs["A"],inputs["C"])
        require(len(mapped)==2,"expected two source edits")
        candidate,joined,stats=replay(job,plugin,base,state,through)
        changes=stats["changes"]
        require(len(changes)==2 and all(c["index"] in hits
                for c,hits in zip(changes,mapped.values(),strict=True)),"edit mapping")
        probed=now()
        control,assembly=r.ordinary(job)
        receipt=checked(control,assembly,candidate,joined)
        require(r.include_paths(job,control.deps)==names and job.source.read_bytes()==inputs["C"]
                and r.headers(job)==(names,headers),"source or includes changed")
        # Re-open and verify the sealed base independently after the native reader.
        seal=base.seal
        del base
        after=state.lstat()
        require(original_stat==after or (os.path.samestat(original_stat,after)
                and original_stat.st_mtime_ns==after.st_mtime_ns
                and original_stat.st_ctime_ns==after.st_ctime_ns),"base state changed")
        require(load(cache,"A",context,inputs["A"],None).seal==seal,"changed A")
        if compare is not None:
            require(compare["format"]==1 and compare["step"]=="C"
                    and compare["profile"]==profile and set(compare["rows"])=={"C"},
                    "different C run")
            prior=compare["rows"]["C"]
            require(prior["context"]==context and prior["source"]==digest(inputs["C"])
                    and prior["control"]==prior["recording"]==prior["candidate"]==control.signatures()
                    and prior["control_asm"]==prior["recorded_asm"]==prior["joined_asm"]==digest(assembly)
                    and prior["replay"]["new_cut"]==stats["new_cut"],"previous C disagreement")
        end=now()
        return dict(format=1,mode="A-to-C",profile=profile,context=context,headers=headers,
                    source=digest(inputs["C"]),anchor_source=digest(inputs["A"]),anchor_seal=seal,
                    replay=stats,scan_ns=scanned-start,replay_ns=probed-scanned,direct_ns=control.elapsed,
                    validation_ns=end-probed,total_ns=end-start,control=receipt,
                    candidate=candidate.signatures(),joined_asm=digest(joined),
                    compared_previous_C=compare is not None,accepted=stats["discarded"]["equal"])
    finally:
        shutil.rmtree(work)


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("archive",type=Path)
    cli.add_argument("cache",type=Path)
    cli.add_argument("--compare",type=Path,help="optional separate C report for a second cross-check")
    args=cli.parse_args()
    os.umask(0o077)
    try:
        old=json.loads(args.compare.read_bytes()) if args.compare is not None else None
        result=run(args.archive,args.cache.absolute(),old)
    except (ValueError,OSError,SubprocessError,KeyError,TypeError) as exc:
        cli.exit(2,f"anchored replay refused: {exc}\n")
    print(canonical(result).decode(),end="")
    if not result["accepted"]:
        cli.exit(2,"anchored replay refused: discarded output differs despite matching controls\n")
