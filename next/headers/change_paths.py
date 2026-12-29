#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise changes to an included system header and to its search path."""
from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory

from time_headers import CLIENT,LAUNCH,LIB,assemble,need,save,sha
from changes import compare


def test(root,image):
    runtime=assemble.hashes()
    need(sha(image/LAUNCH)==CLIENT and all(sha(image/LIB/k)==v for k,v in runtime.items()),"trial image")
    return compare(root,image,runtime,driver="guarded",extra=("--guards",))


if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("image",type=Path)
    parser.add_argument("report",type=Path)
    args=parser.parse_args()
    need(not args.report.exists(),"new report required")
    with TemporaryDirectory() as temp:
        doc=test(Path(temp).resolve(),args.image)
    save(doc,args.report)
