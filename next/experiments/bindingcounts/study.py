#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Count proved absences, retained searches and actual list visits."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"scopewalk"))
from observe import arguments, collect, CASES

FORMS = {"fields":"int key%d;", "methods":"int key%d();", "aliases":"using key%d = int;"}
SIZES = (0, 32, 256, 1024, 4096)
FIELDS = ("calls", "bases", "attempts", "hits", "mismatch",
          "proof_fields", "proof_methods", "old_fields", "old_methods")
BINS = ("empty", "1-3", "4-15", "16-63", "64-255", "256+")


def synthetic(work):
    flags = ["-quiet","-std=gnu++20","-nostdinc","-O2","-frandom-seed=1"]
    cases = {}
    for kind, decl in FORMS.items():
        for size in SIZES:
            body = "\n".join(decl%i for i in range(size))
            for label, parent in (("flat",""), ("derived"," : Parent")):
                name = f"{kind}-{label}-{size}"
                path = work/(name+".cc")
                path.write_text("struct Parent {};\nstruct Class"+parent+" {\n"+body+
                                "\n};\nint size(){return sizeof(Class);}\n")
                cases[name] = (path, flags)
    return cases


def validate(row):
    if (set(row) != set(FIELDS+BINS)
            or any(type(v) is not int or v < 0 for v in row.values())
            or row["mismatch"] or row["hits"] > row["attempts"]
            or row["attempts"]+row["bases"] > row["calls"]
            or sum(row[k] for k in BINS) != row["hits"]):
        raise ValueError("inconsistent counters or predicted absence contradicted by GCC")
    return row


def parse(lines):
    values, = lines
    if not all(v.isdecimal() for v in values):
        raise ValueError("malformed counter")
    return validate(dict(zip(FIELDS+BINS, map(int,values), strict=True)))


def totals(data, names=CASES):
    rows = [validate(data["units"][key]) for key in names]
    summary = {k:sum(row[k] for row in rows) for k in FIELDS+BINS}
    delta = sum(summary["old_"+k]-summary["proof_"+k] for k in ("fields","methods"))
    return dict(**summary, avoided_searches=2*summary["hits"], fewer_visits=delta)


if __name__ == "__main__":
    args = arguments()
    data = collect(args, b"binding-counts ", parse, extra=synthetic)
    data["units"] = {k:v["counts"] for k,v in data["units"].items()}
    print(totals(data))
    with args.output.open("x") as out:
        json.dump(data, out, indent=2)
        out.write("\n")
