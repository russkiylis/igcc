#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Repeat the nested Qt build with the actual package CLI and normal settings."""
from argparse import ArgumentParser
from itertools import permutations
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"experiments/qmlpaths"))
import bench_paths as trial

ORDER={"verify":[("default","checked")],
       "release":list(permutations(("plain","default","extended")))}


def run(path,opts):
    opts.release=Path("/")
    original=trial.edits.builder

    def build(root,folder,side,record,interactive_command=None):
        # Reuse the original fixture and timer. Replace the test-only lab4
        # command with the installed CLI, including the launch cost.
        cmd=["/usr/bin/igcc-lab","edit",folder]
        return original(root,folder,side,record,interactive_command=cmd)

    with patch.object(trial,"ORDERS",ORDER),patch.object(trial.edits,"builder",build):
        data=trial.trial(path,opts)
    data["compiler"]["lab5"]=data["compiler"].pop("lab4")
    data["test"]=trial.input_id(Path(__file__))
    data["entry"]=trial.input_id(Path("/usr/bin/igcc-lab"))
    return data


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    for name in ("sources","plain","output"):
        cli.add_argument(name,type=Path)
    cli.add_argument("--mode",choices=ORDER,required=True)
    args=cli.parse_args()
    trial.require(not args.output.exists(),"fresh report required")
    with TemporaryDirectory() as d:
        report=run(Path(d).resolve(),args)
    trial.save(report,args.output)
