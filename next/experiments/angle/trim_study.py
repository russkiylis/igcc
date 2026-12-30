#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare identical angle-enabled compiler images with and without duplicate retention."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import scale
from scale import run, digest, need
from time_angle import a, HERE

TRIM=HERE/"trim.py"
ORDER=(False,True,True,False)
PAIRS=[("angle",)*len(ORDER)]
ORIGINAL=a.runtime
RECIPE=scale.recipe


def inject(data):
    change=a.assemble.change
    data=change(data,'        cli.add_argument("--guards",',
                '''        cli.add_argument("--trim", action="store_true",
                         help="release inactive duplicates of shared parsers before each prompt")
        cli.add_argument("--guards",''')
    return change(data,'                    report["steps"].append(result)',
                  '''                    if edit and opts.trim:
                        from trim import compact
                        result["trimmed"] = compact(slots)
                    report["steps"].append(result)''')


def runtime(folder,tool):
    files=ORIGINAL(folder,tool)
    s=folder/"session.py"
    s.write_text(inject(s.read_text()))
    files["session.py"]=digest(s.read_bytes())
    (folder/"trim.py").write_bytes(TRIM.read_bytes())
    files["trim.py"]=digest(TRIM.read_bytes())
    return files


def recipe(jobs):
    with patch.object(scale,"WIDTHS",(2,6,12)):
        data=RECIPE(jobs)
    data=a.assemble.change(data,b"@contextmanager\ndef builder(",
                           b"TRIM_ORDER = iter("+repr(ORDER).encode()+b")\n\n@contextmanager\ndef builder(")
    return a.assemble.change(data,b'    if side == "checked":',
                             b'    record["trim"] = next(TRIM_ORDER)\n'
                             b'    if record["trim"]:\n        cmd.append("--trim")\n    if side == "checked":')


def compare(root,opt):
    with patch.dict(run.ORDERS,first=PAIRS),patch.object(a,"runtime",runtime),patch.object(scale,"recipe",recipe):
        doc=scale.record(root,opt)
    doc["experiment"]=digest(Path(__file__).read_bytes())
    need([r["trim"] for r in doc["runs"]]==list(ORDER),"unexpected order")
    return doc


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    for name in ("archive","native","plain","private","profile","output"):
        p.add_argument(name,type=Path)
    p.add_argument("--mode",required=True,choices=("first",))
    p.add_argument("-j",dest="jobs",type=int,choices=(2,12),required=True)
    options=p.parse_args()
    need(not options.output.exists(),"new result required")
    with TemporaryDirectory() as tmp:
        result=compare(Path(tmp).resolve(),options)
    with options.output.open("xb") as f:
        f.write(gzip.compress(json.dumps(result,sort_keys=True,separators=(",",":")).encode(),mtime=0))
