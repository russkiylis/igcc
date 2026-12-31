#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify the pinned Qt Creator Ninja edit report. Only emit totals."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import re
import stat

TOP = {"format", "jobs", "commands", "launcher", "steps"}
COUNTS = {"edges", "hits", "compiled", "count", "link_deps"}
TIMES = {"setup_ns", "ninja_ns", "total_ns", "lookup_ns"}
DIGESTS = {"deps", "members", "archive", "app"}
FIELDS = COUNTS | TIMES | DIGESTS | {"stage", "noop", "products"}
STAGES = ("seed", "gcc", "rewind", "batch")
CHANGED = {"inputeventcommand.cpp", "nodeinstanceserverinterface.cpp"}
MOC = "mocs_compilation.cpp"
# SHA-256 of ar t output for the 46 Unix sources in the featurewide fixture + moc.
MEMBERS = "704765fca92f9f3654bf6a8eab723e4c65534215fc50e57c9e64b38185200049"
LIMIT = 512 << 10


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def checksum(value):
    return (type(value) is str and re.fullmatch("[a-f0-9]{64}", value)
            and value != sha256(b"").hexdigest())


def step(row, name):
    need(type(row) is dict and set(row) == FIELDS and row["stage"] == name, "wrong build step")
    need(all(type(row[k]) is int and 0 <= row[k] < 2**63 for k in COUNTS | TIMES),
         "expected integer counters and nanoseconds")
    hit_count = 41 if name == "batch" else 0
    need(row["hits"] == hit_count and row["compiled"] == 47-hit_count and row["edges"] == 47,
         "unexpected compiler activity")
    need(row["noop"] is True and row["count"] == 1, "unstable graph or incorrect runtime result")
    need((row["lookup_ns"] > 0) == (name == "batch")
         and row["lookup_ns"] <= row["setup_ns"] and row["ninja_ns"] > 0
         and row["total_ns"] == row["setup_ns"] + row["ninja_ns"], "inconsistent timing")
    need(all(checksum(row[k]) for k in DIGESTS), "invalid product digest")
    obj = row["products"]
    need(type(obj) is dict and len(obj) == 47 and MOC in obj and
         all(type(k) is str and re.fullmatch(r"\w+\.cpp", k, re.ASCII)
             and type(v) is list and len(v) == 2 and all(map(checksum, v))
             for k, v in obj.items()), "invalid object or depfile")
    names = sorted(set(obj)-{MOC}) + [MOC]
    members = "".join(k+".o\n" for k in names).encode("ascii")
    need(row["members"] == sha256(members).hexdigest() == MEMBERS,
         "different archive order or translation unit set")


def validate(data):
    need(type(data) is dict and set(data) == TOP and type(data["format"]) is int
         and data["format"] == 1 and type(data["jobs"]) is int and 1 <= data["jobs"] <= 12
         and checksum(data["commands"]) and checksum(data["launcher"]), "wrong experiment")
    rows = data["steps"]
    need(type(rows) is list and len(rows) == 4, "expected four builds")
    for row, name in zip(rows, STAGES, strict=True):
        step(row, name)
    seed, gcc, rewind, batch = rows
    need(len({x["link_deps"] for x in rows}) == 1 and seed["link_deps"] in (0, 1),
         "unexpected link dependencies")
    for left, right in ((seed, rewind), (gcc, batch)):
        need(all(left[k] == right[k] for k in DIGESTS | {"products"}), "product mismatch")
    first, last = seed["products"], gcc["products"]
    need(set(first) == set(last) and seed["deps"] == gcc["deps"]
         and all(first[k][1] == last[k][1] for k in first), "dependencies changed")
    need({k for k in first if first[k][0] != last[k][0]} == CHANGED
         and seed["archive"] != gcc["archive"] and seed["app"] != gcc["app"],
         "edit did not reach the expected objects, archive and executable")
    return dict(jobs=data["jobs"], hits=batch["hits"], compiled=batch["compiled"],
                link_deps=batch["link_deps"],
                gcc_ns=gcc["total_ns"], batch_ns=batch["total_ns"], lookup_ns=batch["lookup_ns"],
                speedup=round(gcc["total_ns"]/batch["total_ns"], 5))


def unique(items):
    result = dict(items)
    need(len(result) == len(items), "duplicate key")
    return result


def check(path):
    before = path.lstat()
    need(stat.S_ISREG(before.st_mode) and 0 < before.st_size <= LIMIT, "bad report size or type")
    raw = path.read_bytes()
    after = path.lstat()
    need(before.st_dev == after.st_dev and before.st_ino == after.st_ino
         and before.st_size == after.st_size and before.st_mtime_ns == after.st_mtime_ns
         and before.st_ctime_ns == after.st_ctime_ns and len(raw) == before.st_size, "report changed")
    return validate(json.loads(raw, object_pairs_hook=unique))


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("report", type=Path)
    try:
        print(json.dumps(check(cli.parse_args().report), sort_keys=True))
    except (OSError, ValueError, RecursionError):
        cli.exit(2, "Ninja report refused\n")
