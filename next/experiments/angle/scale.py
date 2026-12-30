#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Repeat the linked experiment at a higher CMake job count in the same workspace."""
from argparse import ArgumentParser
import gzip
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import time_angle as run
from time_angle import digest, need

WIDTHS=(6,12)


def recipe(jobs):
    need(jobs in WIDTHS,"job count")
    data=Path(run.edits.__file__).read_bytes()
    for old,new in [(b'"--parallel", "2"',b'"--parallel", "%d"'%jobs),
                    (b'"-j2"',b'"-j%d"'%jobs)]:
        need(data.count(old)==1,"launcher changed")
        data=data.replace(old,new)
    return data


def record(root,opt):
    need(len(os.sched_getaffinity(0))>=opt.jobs,"insufficient CPU affinity")
    # Keep the original job-2 harness intact. Only the CMake and CLI -j values differ.
    module=root/"parallel_edits.py"
    data=recipe(opt.jobs)
    module.write_bytes(data)
    spec=spec_from_file_location("parallel_edits",module)
    variant=module_from_spec(spec)
    spec.loader.exec_module(variant)
    with patch.object(run.edits,"builder",variant.builder):
        report=run.record(root,opt)
    report.update(jobs=opt.jobs, builder=digest(data), scale=digest(Path(__file__).read_bytes()))
    return report


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    for name in ("archive","native","plain","private","profile","output"):
        p.add_argument(name,type=Path)
    p.add_argument("--mode",required=True,choices=("balanced","check","first"))
    p.add_argument("-j","--jobs",type=int,required=True,choices=WIDTHS)
    opt=p.parse_args()
    need(not opt.output.exists(),"new result required")
    with TemporaryDirectory() as t:
        d=record(Path(t).resolve(),opt)
    raw=json.dumps(d,sort_keys=True,separators=(",",":")).encode()
    with opt.output.open("xb") as stream:
        stream.write(gzip.compress(raw,mtime=0))
