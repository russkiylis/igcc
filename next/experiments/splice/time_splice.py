#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Time one restricted incremental compilation, then check against fresh GCC."""
from argparse import ArgumentParser
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import monotonic_ns

import observe_stages as obs
from observe_stages import HERE,TOOL,compiler,digest,edit,require
from semantic import Snapshot
from rebuild import ordinary_assembly,prefixes
from trial import save

FILES=("time_splice.py","observe_stages.py","splice.cc","pause.inc","semantic.py","tokens.py",
       "../checkpoint/ranges.py","../functions/build","../functions/rebuild.py",
       "../functions/compare.py","../siblings/creator.py","../resume/driver.py")
SOURCE="725c276ca2f20767c2edccedd8eae1d066e92c00de7da34b8c5e0a7ea9706570"


def scripts():
    return {k:digest((HERE/k).read_bytes()) for k in FILES}


def pair(session,src,sides,check):
    j=session.job
    row=dict(order=list(sides),source=digest(src))
    outputs={}
    for name in sides:
        if name=="ordinary":
            j.write(src)
            result=j.direct(TOOL).success()
            parts=dict(ns=result.elapsed)
        else:
            result,parts=(session.initial() if name=="retain" else session.rebuild(src))
        print(name,round(parts["ns"]/1e9,4),*[f"{k}={v}" for k,v in parts.items()
              if k in ("through","parent_rss_kib","parse_ns","worker_ns","assembly_ns","locations")],flush=True)
        require(not result.diagnostics,"unplanned diagnostic")
        outputs[name]=result
        row[name]=dict(**parts,output=result.signatures())
        if name!="ordinary" and check:
            row[name]["assembly"]=ordinary_assembly(session,j.asm)
    outputs[sides[0]].check(outputs[sides[1]])
    return row


def trial(root,archive,full):
    binary=obs.plugin(root,"splice.cc")
    j,meta=obs.job(root,archive)
    base=j.source.read_bytes()
    require(digest(base)==SOURCE,"unknown input")
    both=edit(edit(base,"loop"),"value")
    session=Snapshot(root,j,binary,base)
    doc=dict(format=1,full=full,compiler=compiler(TOOL),archive=prefixes.ARCHIVE_SHA,options=meta["options"],
             plugin=digest(binary.read_bytes()),scripts=scripts(),jobs=1,pch=False,rounds=[],single={})
    try:
        # All timed paths include assembly. Independent full -S checks are outside.
        doc["base"]=pair(session,base,("retain","ordinary"),True)
        for i in range(4 if full else 1):
            order=("splice","ordinary") if i in (0,3) else ("ordinary","splice")
            doc["rounds"].append(pair(session,both,order,i==0))
        if full:
            for k in ("loop","value"):
                doc["single"][k]=pair(session,edit(base,k),("splice","ordinary"),True)
        start=monotonic_ns()
        session.parent.close()
        doc["close_ns"]=monotonic_ns()-start
    except BaseException:
        for filename in ("facts","offsets","result","delta"):
            path=root/filename
            if path.is_file():
                print(filename,[l[:140] for l in path.read_text().splitlines()
                               if set(l.split())&{"403","512","506","510","713","776"}][:14],flush=True)
        session.parent.close(force=True)
        raise
    print("medians",*(round(median(r[k]["ns"] for r in doc["rounds"])/1e9,4)
                      for k in ("ordinary","splice")))
    return doc


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("archive",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--full",action="store_true")
    o=p.parse_args()
    require(not o.output.exists(),"existing output")
    with TemporaryDirectory() as temp:
        doc=trial(Path(temp).resolve(),o.archive.absolute(),o.full)
    save(o.output,doc)
