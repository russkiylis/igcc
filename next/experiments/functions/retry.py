#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare refusing before the first omission and after it, on the same original."""
from argparse import ArgumentParser
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from rebuild import (TOOL, BAD, HERE, Session, build, compiler, digest, edit, group,
                     paired, prefixes, require, unpack)


def trial(root, archive, tool, rounds):
    plugin = build(root, tool)
    unpack(root, archive)
    jobs, meta = group(root, "lua")
    job, = (j for j in jobs if j.source.name == "settings.cpp")
    original = job.source.read_bytes()
    s = Session(tool, plugin, job, allow_continue=True)
    data = dict(format=1, tool=compiler(tool), archive=prefixes.ARCHIVE_SHA, file=job.source.name,
                options=meta["options"], jobs=1, pch=False, plugin=digest(plugin.read_bytes()),
                inputs={f: digest((HERE/f).read_bytes()) for f in ("rebuild.py", "retry.py", "compare.py",
                                                                   "build", "delta.cc")})
    data["base"] = paired(s, "base", original, True, True)
    data["rounds"] = []
    for i in range(rounds):
        tags = BAD if not i % 2 else BAD[::-1]
        row = dict(order=list(tags))
        for k in tags:
            row[k] = paired(s, k, edit(original, k), (i+BAD.index(k)) % 2 == 0, i == 0)
            require(row[k]["trial"].get("continued") is True, "missing early continuation")
        data["rounds"].append(row)
    both = edit(edit(original, "loop"), "value")
    data["late"] = paired(s, "both", both, True, False, expect_refusal=True)
    require(data["late"]["trial"]["reason"] == "more than one GIMPLE difference"
            and data["late"]["trial"]["retry_ns"] > 0, "missing hard refusal")
    data["recovery"] = paired(s, "loop", edit(original, "loop"), False, True)
    return data


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("--rounds", type=int, choices=(1, 2, 4), default=2)
    args = cli.parse_args()
    require(not args.out.exists(), "output already exists")
    with TemporaryDirectory() as tmp:
        result = trial(Path(tmp).resolve(), args.archive.absolute(), TOOL, args.rounds)
    with args.out.open("x") as f:
        json.dump(result, f, sort_keys=True, indent=2)
        f.write("\n")
