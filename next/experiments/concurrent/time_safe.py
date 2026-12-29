#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure both schedules with the extra check on constexpr bodies, including implicit lambdas."""
from argparse import ArgumentParser
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns

from time_pair import (HERE,TOOL,Concurrent,baseline,compiler,digest,edit,measure,obs,order,
                       prefixes,require,save,scripts,splice,summary)
sys.path.insert(0,str(HERE.parent/"constant_use"))
from try_use import protected
import case
from semantic import edits


def guard_inputs():
    return dict(probe=case.inputs(),runner=digest((HERE/"time_safe.py").read_bytes()))


def guarded(root,archive,plain,full):
    gnu=baseline(root,plain)
    binary=protected(root)
    j,meta=obs.job(root,archive)
    original=j.source.read_bytes()
    require(digest(original)==splice.SOURCE,"unknown input")
    doc=dict(format=1,full=full,compiler=compiler(TOOL),gnu=compiler(gnu),archive=prefixes.ARCHIVE_SHA,
             options=meta["options"],plugin=digest(binary.read_bytes()),scripts=scripts(),guard=guard_inputs(),
             concurrent_jobs=2,serial_jobs=1,pch=False,rounds=[])
    session=Concurrent(root,j,binary,original)
    try:
        doc["base"]=measure(session,gnu,original,("retain","gnu","exp2"),True)
        both=edit(edit(original,"loop"),"value")
        planned=edits(original,both)
        doc["eligible"]=[e.line for e in planned if (e.line,e.column) in session.before]
        print("eligible lines",doc["eligible"],flush=True)
        if len(doc["eligible"])==len(planned):
            for i in range(4 if full else 1):
                doc["rounds"].append(measure(session,gnu,both,order(i),i==0))
        else:
            # Do not weaken the guard or partially apply the user's change.
            doc["fallback"]=measure(session,gnu,both,("gnu","exp2"),False)
        start=monotonic_ns()
        session.parent.close()
        doc["close_ns"]=monotonic_ns()-start
    except BaseException:
        session.parent.close(force=True)
        raise
    if doc["rounds"]:
        summary(doc["rounds"])
    return doc


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("archive",type=Path)
    p.add_argument("plain",type=Path)
    p.add_argument("report",type=Path)
    p.add_argument("--full",action="store_true")
    o=p.parse_args()
    require(not o.report.exists(),"new output required")
    with TemporaryDirectory() as d:
        data=guarded(Path(d).resolve(),o.archive.absolute(),o.plain.resolve(),o.full)
    save(o.report,data)
