#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Look for transferable edit sites in pinned Qt inputs, always checking the compiled output."""
from argparse import ArgumentParser
from dataclasses import replace
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from find_sites import HERE,candidates,require,transform
from semantic import Snapshot,digest,TOOL
sys.path.insert(0,str(HERE.parent/"constant_use"))
from try_use import protected
import case
from trial import save
# The older, pinned Qt driver and backend experiments each have a trial.py.
# Resolve the nested driver while importing the suite and restore the original.
backend=sys.modules.pop("trial")
try:
    sys.path[:0]=[str(HERE.parent),str(HERE.parent/"nested")]
    from trials import jobs,prefixes,tasks,compiler,ALL
finally:
    sys.modules["trial"]=backend

NAMES=tuple(k for k in ALL if k not in ("main-debug","settings"))
FILES=("find_sites.py","measure_sites.py","../concurrent/predict.py","../pass_cost/observe.py","../trials.py")


def scripts():
    return dict(guard=case.inputs(),files={k:digest((HERE/k).read_bytes()) for k in FILES})


def options(j,root):
    return digest(b"\0".join(x.replace(str(root),"<ROOT>").encode() for x in j.flags))


def trial(folder,name,j,plugin,root,attempt):
    original=j.source.read_bytes()
    session=Snapshot(folder,j,plugin,original)
    j.write(original)
    reference=j.direct(TOOL).success()
    require(not reference.diagnostics,"unexpected warning on control")
    try:
        first,info=session.initial()
        first.check(reference)
        scanned,typed,eligible=candidates(session)
        found=[dict(line=e.line,column=e.column,kind=e.kind,index=i) for e,i in eligible]
        d=dict(source=digest(original),options=options(j,root),scanned=scanned,typed=typed,
               candidates=found,base=reference.signatures(),ordinary_ns=reference.elapsed,initial=info)
        print(name,"frames",info["functions"],"sites",scanned,typed,len(found),
              "snapshot MiB",round(info["parent_rss_kib"]/1024,1),flush=True)
        if attempt and eligible:
            e,index=eligible[0]
            changed=transform(original,e)
            j.write(changed)
            control=j.direct(TOOL)
            sample=dict(source=digest(changed),control=control.signatures(),ordinary_ns=control.elapsed)
            d["sample"]=sample
            if control.status or control.diagnostics or control.obj==reference.obj:
                sample["result"]="reference declined"
            else:
                try:
                    out,st=session.rebuild(changed)
                except (ValueError,TimeoutError,OSError) as exc:
                    sample.update(result="refused",reason=exception(exc))
                    print(name,"refusal",sample["reason"],str(exc)[:260],flush=True)
                    session.parent.close(force=True)
                    return d
                sample.update(output=out.signatures(),trial=st)
                sample["result"]="matched" if out.signatures()==control.signatures() else "different"
            print(name,"first edit",e.line,e.kind,sample["result"],
                  round(control.elapsed/1e9,4),round(sample.get("trial",{}).get("ns",0)/1e9,4),flush=True)
        session.parent.close()
        return d
    except BaseException:
        session.parent.close(force=True)
        raise
    finally:
        j.write(original)


def exception(exc):
    for k in ("location","C++","predicate","semantic probe","missing","unexpected","invalid","different","untracked"):
        if k in str(exc):
            return k
    return "unclassified"


def run_group(root,opt):
    plugin=protected(root)
    doc=dict(format=1,attempt=opt.edits,compiler=compiler(TOOL),archive=prefixes.ARCHIVE_SHA,
             scripts=scripts(),plugin=digest(plugin.read_bytes()),tasks=tasks.PIN,cases={})
    for key,j in jobs(root,opt.archive,opt.task,NAMES):
        flags=options(j,root)
        # The post-IPA probe only accepts -O0 -g0. Preserve both flag hashes.
        extra=["-O0","-g0"]
        j=replace(j,flags=[*j.flags,*extra])
        with TemporaryDirectory(dir=root) as folder:
            d=trial(Path(folder),key,j,plugin,root,opt.edits)
            d.update(original=flags,extra=extra)
            doc["cases"][key]=d
    require(set(doc["cases"])==set(NAMES),"missing job")
    return doc


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    for k in ("archive","task","out"):
        p.add_argument(k,type=Path)
    p.add_argument("--edits",action="store_true")
    opt=p.parse_args()
    require(not opt.out.exists(),"existing output")
    with TemporaryDirectory() as tmp:
        data=run_group(Path(tmp).resolve(),opt)
    save(opt.out,data)
