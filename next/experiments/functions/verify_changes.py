#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Recompute all function-level totals from the recorded real source experiment."""
from argparse import ArgumentParser
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import compare
from compare import HERE, digest, require
from verify_family import EMPTY, RESULTS, positive, raw, sha, successful

CHANGES_SHA = "8bebc1403ca8bf985844b060a66ea6b4fb86da88f71ac5785c8da17c61adad26"


def verify(doc, archive=None):
    lua = json.loads(raw(RESULTS, "lua"))
    require(doc["format"] == 1 and doc["archive"] == lua["archive"] == compare.prefixes.ARCHIVE_SHA
            and doc["tool"] == lua["reference"] and doc["options"] == lua["meta"]["options"]
            and doc["file"] == "settings.cpp" and set(doc["changes"]) == set(compare.CHANGES)
            and doc["script"] == digest((HERE/"compare.py").read_bytes()), "wrong inputs")
    base = doc["base"]
    n = base["count"]
    require(positive(n) and base["source"] == lua["meta"]["files"][doc["file"]], "original source")

    def check(row):
        require(row["count"] == row["gimple_count"] == n and row["direct"] == row["split"]
                and row["direct"]["stderr"] == EMPTY and row["direct"]["deps"] == base["direct"]["deps"]
                and all(sha(row[k]) for k in ("source", "assembly", "outside"))
                and all(positive(row[k]) for k in ("direct_ns", "dump_ns", "assemble_ns", "object_size",
                                                    "bytes", "outside_bytes"))
                and row["outside_bytes"] < row["bytes"], "compilation control")
        successful(row["direct"])

    check(base)
    rows = [base]
    for key in compare.CHANGES:
        item = doc["changes"][key]
        row, c = item["after"], item["compare"]
        check(row)
        rows.append(row)
        require(c["overlap"] == n and c["outside_unchanged"] is (row["outside"] == base["outside"])
                and c["asm"]["total_bytes"] + row["outside_bytes"] == row["bytes"], "coverage")
        if c["outside_unchanged"]:
            require(row["outside_bytes"] == base["outside_bytes"], "outside assembly size")
        cells = [c[f"ir{ir}_asm{asm}"] for ir in (0, 1) for asm in (0, 1)]
        require(all(type(v) is int and v >= 0 for v in cells) and sum(cells) == n, "overlap table")
        for kind, changes in (("asm", cells[0]+cells[2]), ("ir", cells[0]+cells[1])):
            x = c[kind]
            require(x["different"] == changes and x["unchanged"] == n-changes
                    and x["inserted"] == x["removed"] == 0 and x["same_order"] is True
                    and positive(x["same_bytes"]) and positive(x["total_bytes"])
                    and x["same_bytes"] < x["total_bytes"], "block accounting")
        print(key, "changed asm / changed IR / same IR but different asm / outside unchanged",
              c["asm"]["different"], c["ir"]["different"], cells[2], c["outside_unchanged"])
    for field in (lambda r: r["assembly"], lambda r: r["source"], lambda r: r["direct"]["obj"]):
        require(len({field(r) for r in rows}) == len(rows), "missing edit")

    if archive:
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            compare.unpack(root, archive)
            jobs, meta = compare.group(root, "lua")
            job, = (j for j in jobs if j.source.name == doc["file"])
            initial = job.source.read_bytes()
            require(meta == lua["meta"] and digest(initial) == base["source"], "source plan")
            for key, item in doc["changes"].items():
                require(digest(compare.edit(initial, key)) == item["after"]["source"], key)


def recorded():
    data = raw(HERE/"results", "changes")
    require(digest(data) == CHANGES_SHA, "report bytes")
    return json.loads(data)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--archive", type=Path)
    args = cli.parse_args()
    verify(recorded(), args.archive)
