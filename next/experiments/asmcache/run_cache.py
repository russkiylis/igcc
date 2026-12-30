#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""A -> B -> C on one pinned Qt input, never a compiler launcher."""
from argparse import ArgumentParser
from hashlib import file_digest
import os
from pathlib import Path
import shutil
from subprocess import SubprocessError
from time import monotonic_ns as now

from boundary import (ENV,HERE,LIMIT,TOOL,compiler,digest,edit,frames,group,join,layout,lines,
                      predict,prefixes,require,run,source,unpack)
from snapshot import canonical,checked,load,private,save

INPUT="src/plugins/lua/bindings/settings.cpp"
FILES=("run_cache.py","snapshot.py","boundary.py","../checkpoint/checkpoint.inc",
       "../checkpoint/compose.py","../checkpoint/ranges.py","../functions/build",
       "../functions/compare.py","../functions/delta.cc","../functions/rebuild.py",
       "../siblings/creator.py","../siblings/bench.py","../resume/driver.py",
       "../resume/launch.py","../resume/build_test.py","../resume/cases.py",
       "../../review/prefixes.py","../../../bench/github/check.py",
       "../../../bench/github/quick.py","../../../bench/edit/fixture.py")


def sha_file(path):
    with path.open("rb") as f:
        return file_digest(f,"sha256").hexdigest()


def scripts():
    return {s:sha_file(HERE/s) for s in FILES}


def versions(original):
    first=edit(original,"loop")
    return dict(A=original,B=first,C=edit(first,"value"))


def build(root):
    (root/"delta.cc").write_bytes(source())
    shutil.copyfile(HERE.parent/"functions/build",root/"build")
    plugin=root/"delta.so"
    p=run(["bash",root/"build",TOOL,plugin],root)
    require(p.returncode==0 and not p.stderr and plugin.is_file(),("build delta",p.stderr[:600]))
    return plugin


def include_paths(job,deps):
    # These particular paths have no Make quoting. Decline anything else.
    head=job.target.encode()+b":"
    require(deps.startswith(head) and deps.endswith(b"\n"),"bad dependency rule")
    data=deps[len(head):].replace(b"\\\n",b" ")
    require(not any(t in data for t in (b"\\",b"\0",b"$",b"#",b":",b".gch")),
            "unsupported dependency spelling or PCH")
    paths={(job.cwd/Path(os.fsdecode(t))).resolve(strict=True) for t in data.split()}
    require(job.source in paths and len(paths)>1,"missing source or headers")
    return sorted(paths-{job.source})


def headers(job):
    # Discover the inputs again. Do not read paths supplied by a disk manifest.
    p=run([TOOL,*job.flags,"-M","-MT",job.target,job.source],job.cwd)
    require(not p.returncode and not p.stderr,"dependency scan")
    paths=include_paths(job,p.stdout)
    signature=digest(canonical([(str(f),sha_file(f)) for f in paths]))
    return paths,signature


def profile(job,meta,plugin):
    info=compiler(TOOL)
    require(info["target"]=="x86_64-linux-gnu" and "-O0" in job.flags,"unsupported target")
    assembler=run([TOOL,"-print-prog-name=as"],job.cwd)
    require(not assembler.returncode and not assembler.stderr,"assembler query")
    program=assembler.stdout.decode().strip()
    path=shutil.which(program,path=ENV["PATH"])
    require(path,"assembler not found")
    cmd=[str(t) for t in job.command(TOOL,assembly=True)]
    return dict(compiler=info,driver=sha_file(TOOL),assembler=sha_file(Path(path)),
                flags=digest(canonical(cmd)),environment=digest(canonical(ENV)),
                archive=prefixes.ARCHIVE_SHA,plan=prefixes.PLAN_SHA,options=meta["options"],
                plugin=sha_file(plugin),generated=digest(source()),scripts=scripts())


def reset(job):
    job.reset()
    job.asm.unlink(missing_ok=True)


def ordinary(job):
    """Two independent invocations without the plugin, -c and -S."""
    direct=job.direct(TOOL).success()
    require(not direct.diagnostics and b".gch" not in direct.deps,"unexpected direct diagnostic or PCH")
    reset(job)
    p=run(job.command(TOOL,assembly=True),job.cwd)
    require(not p.returncode and not p.stdout and not p.stderr
            and job.dep.read_bytes()==direct.deps,"normal assembly control")
    return direct,job.asm.read_bytes()


def invoke(job,plugin,base=None,through=0):
    """Each invocation starts a fresh compiler and writes only to the private job."""
    reset(job)
    replay=base is not None
    work=job.out/("replay" if replay else "record")
    work.mkdir()
    event=work/"events"
    state=work/"state"
    action="rollback" if replay else "record"
    opt=[f"-fplugin={plugin}",f"-fplugin-arg-delta-{action}={state}",
         f"-fplugin-arg-delta-events={event}"]
    if replay:
        # Only pass the exact bytes just verified to the native reader.
        state.write_bytes(base.state)
        opt.append(f"-fplugin-arg-delta-through={through}")
    cmd=job.command(TOOL,assembly=True)
    cmd[1:1]=opt
    start=now()
    p=run(cmd,job.cwd)
    compiled=now()
    require(not p.returncode and not p.stderr and not p.stdout and job.dep.is_file(),
            ("compiler refused or failed",p.returncode,p.stderr[:400]))
    require(0<job.asm.stat().st_size<LIMIT and 0<event.stat().st_size<16<<20,
            "missing assembly or events")
    assembly=job.asm.read_bytes()
    events=event.read_bytes()
    details={}
    if replay:
        first=lines(events)[0]
        require(not first.startswith("continued "),("GCC declined reuse",first[:140]))
        assembly,details=join(base.assembly,assembly,base.index,events,through)
        job.asm.rename(work/"poisoned.bin")
        with job.asm.open("xb") as dst:
            dst.write(assembly)
        blobs=None
    else:
        require(0<state.stat().st_size<LIMIT,"record size")
        blobs=(state.read_bytes(),assembly,events)
    assembled=now()
    p=run([TOOL,"-c",job.asm,"-o",job.obj],job.cwd)
    end=now()
    require(not p.returncode and not p.stderr and not p.stdout,("assembler",p.stderr[:300]))
    product=job.result(0,b"",end-start).success()
    stats=dict(compile_ns=compiled-start,prepare_ns=assembled-compiled,assemble_ns=end-assembled,
               ns=end-start,**details)
    return product,assembly,blobs,stats


def phase(job,plugin,inputs,profile_info,slot,cache):
    """Do not advance from B to C by carrying assembly offsets from A."""
    start=now()
    job.write(inputs[slot])
    names,fingerprint=headers(job)
    context=digest(canonical(dict(profile=profile_info,headers=fingerprint)))
    scanned=now()
    predecessor=None
    trial=None
    replay=None
    if slot!="A":
        a=load(cache,"A",context,inputs["A"],None)
        base=a
        before=inputs["A"]
        if slot=="C":
            parent=a.seal
            del base,a
            base=load(cache,"B",context,inputs["B"],parent)
            before=inputs["B"]
        predecessor=base.seal
        through,mapped=predict(base.spans,before,inputs[slot])
        candidate,joined,_,replay=invoke(job,plugin,base,through)
        require(all(any(c["index"] in hits for c in replay["changes"])
                    for hits in mapped.values()),"unrepresented source edit")
        require(all(any(c["index"] in hits for hits in mapped.values())
                    for c in replay["changes"]),"unexpected changed function")
        trial=(candidate,joined)
    probed=now()
    control,ordinary_s=ordinary(job)
    require(include_paths(job,control.deps)==names,"dependency set changed during compilation")
    if trial:
        checked(control,ordinary_s,*trial)
    verified=now()
    # A fresh full recording is intentionally charged separately. A replay
    # produces no valid next-generation frame stream.
    recording,recorded_s,blobs,stats=invoke(job,plugin)
    if trial:
        layout(base.index,frames(blobs[0],len(recorded_s)),replay)
    require(job.source.read_bytes()==inputs[slot] and headers(job)==(names,fingerprint),
            "source or headers changed during verification")
    seal=save(cache,slot,context,inputs[slot],predecessor,blobs,control,ordinary_s,recording,trial)
    finished=now()
    row=dict(source=digest(inputs[slot]),headers=fingerprint,context=context,
             parent=predecessor,seal=seal,control=control.signatures(),control_asm=digest(ordinary_s),
             direct_ns=control.elapsed,scan_ns=scanned-start,replay_ns=probed-scanned,
             validation_ns=verified-probed,refresh_ns=finished-verified,total_ns=finished-start,
             bytes=sum(len(b) for b in blobs),record=stats,recorded_asm=digest(recorded_s),
             recording=recording.signatures(),replay=replay)
    if trial:
        row.update(candidate=candidate.signatures(),joined_asm=digest(joined))
    print(slot,"direct %.3fs, replay + scan %.3fs, controls %.3fs, refresh %.3fs" %
          (control.elapsed/1e9,(probed-start)/1e9,(verified-probed)/1e9,(finished-verified)/1e9),
          flush=True)
    return row


def run_all(archive,cache,step):
    if step in ("A","all"):
        cache.mkdir(mode=0o700)
    private(cache)
    work=cache/"work"
    work.mkdir(mode=0o700)  # Exclusive. Never clean a previous checkout.
    try:
        plugin=build(work)
        unpack(work,archive)
        jobs,meta=group(work,"lua")
        job,=(j for j in jobs if j.source==work/"ide"/INPUT)
        inputs=versions(job.source.read_bytes())
        info=profile(job,meta,plugin)
        report=dict(format=1,step=step,profile=info,rows={})
        for key in ("ABC" if step=="all" else step):
            require(not (cache/key).exists(),"refuse to overwrite a sealed version")
            if key!="A" and step=="all":
                # Per-step paths are exclusive, as they are after a restart.
                for d in (work/"record",work/"replay"):
                    if d.exists():
                        shutil.rmtree(d)
            report["rows"][key]=phase(job,plugin,inputs,info,key,cache)
        return report
    finally:
        shutil.rmtree(work)


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("archive",type=Path)
    cli.add_argument("cache",type=Path)
    cli.add_argument("report",type=Path)
    cli.add_argument("--step",choices=("A","B","C","all"),default="all")
    args=cli.parse_args()
    os.umask(0o077)
    try:
        require(not args.report.exists(),"existing report")
        result=run_all(args.archive,args.cache.absolute(),args.step)
        with args.report.open("xb") as f:
            f.write(canonical(result))
    except (ValueError,OSError,SubprocessError) as exc:
        cli.exit(2,f"asmcache refused: {exc}\n")
