#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check whether two names of an unchanged inode produce two different C++ objects."""
from argparse import ArgumentParser
import gzip
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from changes import CHANGED, Job, LIVE, TOOL, compiler, digest, focus, require

START=b"#include <api.h>\n"
BODY=b"const char *where() { return location; }\nint result() { return number; }\n"
TEXT=b'constexpr const char *location = __FILE__;\n#include "value.h"\n'
MODES=("fixed","retarget","retarget-include-only","short-to-long","long-to-short","two-long",
       "user","disabled","same-target","other-file","no-link")


def exercise(root,key,tool):
    folder=root/key
    folder.mkdir()
    search=folder/"public-interface"
    a,b=folder/"a",folder/"b"
    if key in ("two-long","long-to-short"):
        a=folder/"first-much-longer-directory-name"
    if key in ("two-long","short-to-long"):
        b=folder/"second-much-longer-directory-name"
    for d,value in ((a,14),(b,42),(search,55)):
        d.mkdir()
        (d/"value.h").write_text(f"constexpr int number = {value};\n")
    text=TEXT if key!="retarget-include-only" else b'#include "value.h"\n'
    x,y,link=[d/"api.h" for d in (a,b,search)]
    x.write_bytes(text)
    os.link(x,y)
    if key=="no-link":
        os.link(x,link)
    else:
        link.symlink_to(x)
    flags=["-std=gnu++20","-O0", "-I" if key=="user" else "-isystem",str(search)]
    if key=="disabled":
        flags.append("-fno-canonical-system-headers")
    source=folder/"edit.cpp"
    job=Job(folder,source,folder,flags,len(START))
    job.write(START+(BODY if key!="retarget-include-only" else BODY.splitlines(keepends=True)[-1]))
    stat=link.stat()
    before=job.direct(TOOL).success()
    job.direct(tool).success().check(before)
    with focus.SingleFile(job,tool) as p:
        initial=p.compile().success()
        initial.check(before)
        if key=="other-file":
            (search/"unused.h").write_text("/* unrelated */\n")
        elif key not in ("fixed","no-link"):
            link.unlink()
            link.symlink_to(x if key=="same-target" else y)
        current=link.stat()
        fields=("st_dev","st_ino","st_ctime_ns","st_mtime_ns","st_size","st_mode","st_uid","st_gid")
        require(all(getattr(stat,k)==getattr(current,k) for k in fields),"inode changed")
        changed=p.compile()
    direct=job.direct(TOOL).success()
    job.direct(tool).success().check(direct)
    different=direct.obj!=before.obj
    require(different==(key in ("retarget","retarget-include-only","short-to-long","long-to-short")),
            ("unexpected lookup",key,different))
    require((direct.deps!=before.deps)==different and not before.diagnostics and not direct.diagnostics,"lookup deps")
    if changed.status==125:
        require(changed.diagnostics==CHANGED and not changed.obj,"incorrect refusal")
        state="refused"
    elif changed.signatures()==direct.signatures():
        state="current"
    else:
        changed.check(before)
        state="stale"
    with focus.SingleFile(job,tool) as fresh:
        updated=fresh.compile().success()
        updated.check(direct)
    print(key,state,flush=True)
    return dict(initial=initial.signatures(),before=before.signatures(),refreshed=updated.signatures(),
                direct=direct.signatures(),trial=changed.signatures(),state=state)


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("tool",type=Path)
    parser.add_argument("out",type=Path)
    parser.add_argument("--observe",action="store_true",help="record the old compiler as a negative control")
    opt=parser.parse_args()
    tool=opt.tool.resolve(strict=True)
    require(not opt.out.exists(),"existing report")
    doc=dict(format=1,script=digest(Path(__file__).read_bytes()),engine=compiler(tool),
             reference=compiler(TOOL),cases={})
    with TemporaryDirectory() as t:
        for k in MODES:
            item=doc["cases"][k]=exercise(Path(t).resolve(),k,tool)
            if not opt.observe:
                require(item["state"]!="stale",("outdated result",k))
    with opt.out.open("xb") as f:
        f.write(gzip.compress((json.dumps(doc,sort_keys=True)+"\n").encode(),mtime=0))


if __name__=="__main__":
    main()
