#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Rerun the C++ dialect and error corpus at the larger token boundary."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"experiments/resume"))
import matrix
import verify
from driver import Job, Parent, compiler, digest, require

# va_gc::reserve rounds the byte allocation up and recalculates capacity.
# A reserve of 2**21 slots is a minimum, not the point of refusal.
LONG = (1 << 21)+8192
# Over five million tokens, still below the independent 8 MiB file cap.
LIMIT = (b";"*128+b"\n")*40960
LEVELS = ("-O0", "-O0 -g", "-Og -g", "-O2")


def run_edge(tmp, tool, ref, level):
    (tmp/"base.hpp").write_bytes(matrix.HEADER)
    (tmp/"also.hpp").write_bytes(b"inline int next() { return 9; }\n")
    flags = [*matrix.FLAGS, "-std=c++20", "-Wall", "-Wextra", *level.split()]
    p = matrix.PREFIX
    job = Job(tmp, tmp/"source.cpp", tmp, flags, len(p))
    job.write(p+matrix.EDGES["simple"])
    rows = []
    with Parent(job, tool) as parent:
        for name, body in matrix.EDGES.items():
            rows.append(matrix.compare(name, parent, job, ref, name not in matrix.ERRORS, p+body))
        expanded = matrix.compare("expanded", parent, job, ref, True, p+b";\n"*LONG)
        for tag, src in (("prefix", p.replace(b"base", b"also")+matrix.EDGES["simple"]),
                         ("short", b"int n;\n"), ("limit", p+LIMIT)):
            job.write(src)
            result = parent.compile()
            require(result.status == 125 and result.diagnostics.startswith(b"igcc-resume:")
                    and not result.obj, f"bad refusal for {tag} at {level}, {result.status}, "
                    f"{result.diagnostics[:220]!r}, object={bool(result.obj)}")
            if tag == "limit":
                require(b"suffix token limit" in result.diagnostics, "wrong limit")
            rows.append(dict(name=tag, source=digest(src), resume=result.signatures()))
        rows.append(matrix.compare("after-refusal", parent, job, ref, True, p+matrix.EDGES["simple"]))
    return dict(level=level, rows=rows, expanded=expanded)


def check(doc):
    verify.verify_matrix(doc)
    require(doc["harness"] == digest(Path(__file__).read_bytes()), "boundary harness")
    for r in doc["edges"]:
        verify.compare(r["expanded"], True)
        require(r["expanded"]["source"] == digest(matrix.PREFIX+b";\n"*LONG)
                and r["rows"][-2]["source"] == digest(matrix.PREFIX+LIMIT), "wrong sizes")


def collect(sources):
    tool = Path("/usr/lib/igcc-lab/cxx")
    ref = Path("/usr/lib/igcc/toolchains/16/bin/g++")
    doc = dict(format=1, compiler=compiler(tool), reference=compiler(ref), scripts=matrix.fingerprints(),
               matrix=digest(Path(matrix.__file__).read_bytes()), inputs=matrix.dialects.inputs(),
               harness=digest(Path(__file__).read_bytes()), edges=[], dialects=[])
    raw = (sources/"gcc/c-family/c.opt").read_bytes()
    require(digest(raw) == matrix.OPT_SHA and
            set(re.findall(r"^std=(\S*\+\+\S+)$", raw.decode(), re.M)) == set(matrix.dialects.DIALECTS),
            "unexpected dialect mapping")
    with TemporaryDirectory() as scratch:
        tmp = Path(scratch).resolve()
        for f in matrix.dialects.INPUTS:
            shutil.copyfile(matrix.HEADERS/f, tmp/f)
        for level in LEVELS:
            doc["edges"].append(run_edge(tmp, tool, ref, level))
            print("verified", level, flush=True)
        for name in matrix.DIALECTS:
            doc["dialects"].append(matrix.mode_test(tmp, tool, ref, name))
    check(doc)
    return doc


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    cli.add_argument("--source", type=Path)
    args = cli.parse_args()
    if args.source:
        require(not args.output.exists(), "output already exists")
        payload = json.dumps(collect(args.source), indent=2, sort_keys=True)+"\n"
        with args.output.open("xb") as f:
            f.write(gzip.compress(payload.encode(), mtime=0))
    else:
        check(json.loads(gzip.decompress(args.output.read_bytes())))
