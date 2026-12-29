#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""A directory shadows a later header. Change it while the private compiler is waiting."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from reasons import LIVE, compiler, digest, focus, prepare, require
from observe import TOOL, Job

START=b"#include <value.h>\n"
BODY=b"int value() {return picked+1;}\n"
HIGH=b"constexpr int picked=47;\n"
LOW=b"constexpr int picked=13;\n"
CHANGED=b"igcc-resume: include search changed\n"
MODES=("unchanged","sibling","body","new-header","new-link","missing","replaced",
       "permission","contents","retarget","lower","higher","pch-directory","pch-file")


def setup(path, kind):
    path.mkdir()
    a,b,c=[path/k for k in ("first","next","last")]
    for d in (a,b,c):
        d.mkdir()
    high=b/"value.h"
    low=c/"value.h"
    low.write_bytes(LOW)
    if kind=="retarget":
        (path/"d1").mkdir()
        high.symlink_to(path/"d1",target_is_directory=True)
    else:
        high.mkdir()
    job=Job(path,path/"x.cpp",path,["-O0","-std=gnu++20","-nostdinc","-nostdinc++",
                                    "-I"+str(a),"-I"+str(b),"-I"+str(c)],len(START))
    job.write(START+BODY)
    return job,high,low


def mutate(job,high,low,k):
    path=job.cwd
    if k=="unchanged":
        return
    if k=="body":
        job.write(START+BODY.replace(b"+1",b"+9"))
    elif k=="sibling":
        (high.parent/"other.h").write_bytes(HIGH)
    elif k in ("new-header","new-link","missing","replaced"):
        high.rename(path/"old")
        if k=="new-header":
            high.write_bytes(HIGH)
        if k=="new-link":
            (path/"picked.h").write_bytes(HIGH)
            high.symlink_to(path/"picked.h")
        if k=="replaced":
            high.mkdir()
    elif k=="permission":
        high.chmod(0o111)
    elif k=="contents":
        (high/"unused.h").write_bytes(HIGH)
    elif k=="retarget":
        (path/"d2").mkdir()
        high.unlink()
        high.symlink_to(path/"d2",target_is_directory=True)
    elif k=="lower":
        low.write_bytes(HIGH)
    elif k=="higher":
        (path/"first/value.h").write_bytes(HIGH)
    elif k=="pch-directory":
        (high.parent/"value.h.gch").mkdir()
    elif k=="pch-file":
        (high.parent/"value.h.gch").write_bytes(b"placeholder")
    else:
        raise ValueError(k)


def run_case(root,k,tool):
    job,high,low=setup(root/k,k)
    cached=prepare(job,LIVE,False)
    require(cached==dict(ready=False,reason=None),"expected lab2 refusal")
    before=job.direct(TOOL).success()
    require(str(low).encode() in before.deps and not before.diagnostics,"wrong initial header")
    try:
        with focus.SingleFile(job,tool) as p:
            history=p.observe()
            initial=p.compile().success()
            initial.check(before)
            mutate(job,high,low,k)
            response=p.compile()
        record=dict(history=history,base=before.signatures(),initial=initial.signatures(),
                    after=response.signatures(),lab=cached)
        if k in ("unchanged","sibling","body"):
            expected=job.direct(TOOL).success()
            response.check(expected)
            require((response.obj!=before.obj)==(k=="body"),"unchanged output or stale body")
            record["direct"]=expected.signatures()
        else:
            require(response.status==125 and response.obj is None and response.diagnostics==CHANGED,
                    ("missed change",k,response.status,response.diagnostics[:170]))
            if k in ("pch-directory","pch-file"):
                require(prepare(job,tool,False)==dict(ready=False,reason=None),"accepted a PCH candidate")
                record["new_prefix_refused"]=True
            elif k!="permission":
                expected=job.direct(TOOL).success()
                require(not expected.diagnostics,"warning during rebuild")
                changed=k in ("new-header","new-link","lower","higher")
                require((expected.obj!=before.obj)==changed,"wrong new header")
                with focus.SingleFile(job,tool) as p:
                    fresh=p.compile().success()
                    fresh.check(expected)
                record.update(direct=expected.signatures(),fresh=fresh.signatures())
        print(k,response.status,flush=True)
        return record
    finally:
        if k=="permission":
            high.chmod(0o700)


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("tool",type=Path)
    cli.add_argument("result",type=Path)
    opt=cli.parse_args()
    tool=opt.tool.resolve(strict=True)
    require(not opt.result.exists(),"existing report")
    doc=dict(format=1,script=digest(Path(__file__).read_bytes()),engine=compiler(tool),cases={},
             lab=compiler(LIVE),reference=compiler(TOOL))
    with TemporaryDirectory() as tmp:
        for k in MODES:
            doc["cases"][k]=run_case(Path(tmp).resolve(),k,tool)
    with opt.result.open("xb") as f:
        f.write(gzip.compress((json.dumps(doc,sort_keys=True)+"\n").encode(),mtime=0))
