#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build a private copy of the Python runtime for tests and offline checks."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import shutil

HERE = Path(__file__).resolve().parent
NEXT = HERE.parent
RUNTIME = HERE/"runtime"
VERSION = "0.5.1~lab4"
RUNTIME_FILES = {
    **{k+".py":RUNTIME/(k+".py") for k in ("session", "entry", "editor", "planner", "pipeline")},
    **{k+".py":NEXT/"lab"/(k+".py") for k in ("main", "measure", "plan")},
    **{k:NEXT/"launch"/k for k in ("environment.inc", "routes.py", "workers.py")},
    "record.py": NEXT/"editor/record.py",
    "driver.py": NEXT/"experiments/resume/driver.py",
    "branch.py": NEXT/"experiments/watch/branch.py",
}


def need(ok, message):
    if not ok:
        raise ValueError(message)


def hashes():
    return {k:sha256(f.read_bytes()).hexdigest() for k,f in RUNTIME_FILES.items()}


def stage(out):
    need(not out.exists() and not out.is_symlink(), "expected a new test directory")
    out.mkdir(mode=0o700)
    for name, src in RUNTIME_FILES.items():
        if src.suffix == ".py":
            compile(src.read_bytes(), name, "exec")
        shutil.copyfile(src, out/name)


if __name__=="__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("out",type=Path)
    stage(p.parse_args().out)
