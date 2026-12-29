#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare two independently packaged compilers, without distributing any local paths."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
import sys

from stage import NEXT, need
sys.path.insert(0,str(NEXT/"editor"))
import rebuilt as tools

RECORDS=("smoke","switches","clock","dialects","edit-dialects","faults","fallbacks")


def capture(args):
    rebuilt,=(args.build/"dist").glob("*.deb")
    first,other=(tools.binary(p) for p in (args.deb,rebuilt))
    before=first["files"]
    after=other["files"]
    need(set(before)==set(after),"different file lists")
    changed=sorted(k for k,v in before.items() if v!=after[k])
    for r in first,other:
        r["files"]=len(r["files"])
    def digest(rel):
        return tools.file(args.build/rel)

    units={k:digest(("debug/" if k=="parser.cc" else "combined/")+k) for k in tools.NAMES}
    meta=dict(format=1,script=tools.file(Path(__file__)),helper=tools.file(Path(tools.__file__)),
              source=tools.file(args.source),original=first,rebuilt=other,changed=changed,units=units,
              before_bolt=digest("debug/cc1plus"),before_hooks=digest("native/optimized/gcc/cc1plus"),
              profdata=digest("native/compiler.profdata"),profile=digest("../profiles/editor.fdata"),
              manifest=digest("../SHA256SUMS"),inputs=len((args.build.parent/"SHA256SUMS").read_text().splitlines()))
    meta["demo"]=json.loads(Path(str(args.log)+"-demo.json").read_bytes())
    for key in RECORDS:
        raw=Path(str(args.log)+"-"+key+".json.gz").read_bytes()
        meta[key]=json.loads(gzip.decompress(raw))
    return meta


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    for name in ("deb","source","build","log","output"):
        cli.add_argument(name,type=Path)
    opts=cli.parse_args()
    doc=capture(opts)
    print("changed",doc["changed"],"same text",doc["original"]["text"]==doc["rebuilt"]["text"])
    data=(json.dumps(doc,sort_keys=True,separators=(",",":"))+"\n").encode()
    need(b"/work/" not in data and b"/home/" not in data and b"/tmp/" not in data,"private path")
    with opts.output.open("xb") as out:
        out.write(gzip.compress(data,mtime=0))
