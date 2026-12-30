#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Six-job cross-check with one forward and one reverse pass."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import scale

ORDERS=[scale.run.SIDES,scale.run.SIDES[::-1]]


def two_passes():
    return patch.dict(scale.run.ORDERS,balanced=ORDERS)


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    for name in ("archive","native","plain","private","profile","output"):
        p.add_argument(name,type=Path)
    p.add_argument("-j",type=int,choices=(6,),dest="jobs",required=True)
    p.add_argument("--mode",choices=("balanced",),required=True)
    opt=p.parse_args()
    scale.need(not opt.output.exists(),"new output")
    with TemporaryDirectory() as t,two_passes():
        report=scale.record(Path(t).resolve(),opt)
    report["order_script"]=scale.digest(Path(__file__).read_bytes())
    raw=json.dumps(report,sort_keys=True,separators=(",",":")).encode()
    with opt.output.open("xb") as f:
        f.write(gzip.compress(raw,mtime=0))
