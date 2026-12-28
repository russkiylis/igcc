#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify six semantic edits, AUTOMOC, linked binaries, QtTest passes and compiler comparisons."""
from argparse import ArgumentParser
from pathlib import Path
import json

import qt_tasks as q
from verify_focus import HERE, audit, compiler, edits, digest, pos, read, require, session, sha, summary

CHANGES = ("method", "lambda", "priority", "parameter-pack", "atomic", "moc-slot")


def verify(doc, checked):
    require(doc["source"] == q.PIN and doc["jobs"] == 2 and sha(doc["options"])
            and doc["mode"] == ("checked" if checked else "balanced") and doc["format"] == 1
            and doc["script"] == digest(Path(q.__file__).read_bytes())
            and doc["focus"] == digest((HERE/"focus.py").read_bytes())
            and doc["launch"] == digest(Path(edits.__file__).read_bytes())
            and doc["reference"] == compiler(audit.REF), "harness")
    if not checked:
        require(doc["plain"] == compiler(audit.PLAIN), "control")
    require(tuple(e["kind"] for e in doc["edits"]) == CHANGES and len({e["sha"] for e in doc["edits"]}) == 6
            and all(sha(e["sha"]) for e in doc["edits"]), "edits")
    apps = [doc["initial"], *doc["products"]]
    require(len(apps) == 7 and len({a["binary"] for a in apps}) == 7, "application versions")
    targets = set(apps[0]["objects"])
    target, = (k for k in targets if k.endswith("/"+q.SOURCE+".o"))
    require(len(targets) == 2 and any(k.endswith("/mocs_compilation.cpp.o") for k in targets), "AUTOMOC object")
    for i, a in enumerate(apps):
        require(set(a["objects"]) == targets and all(sha(a[k]) for k in ("moc", "sections","binary")),
                "linked products")
        for k,v in a["objects"].items():
            require(not Path(k).is_absolute() and ".." not in Path(k).parts and sha(v["obj"])
                    and sha(v["deps"]) and pos(v["count"]), "object and headers")
        require(a["tests"] == q.expected(i == 6), "missing QtTest case")
        if i:
            q.delta(apps[i-1], a, i == 6)
    order = ["checked"] if checked else [s for group in edits.ORDERS for s in group]
    require([r["side"] for r in doc["runs"]] == order, "trial order")
    matches = [edits.fingerprint(a) for a in apps[1:]]
    for r in doc["runs"]:
        require([s["products"] for s in r["steps"]] == matches, "different output for one compiler")
        for s in r["steps"]:
            n = s["ninja"]
            require(pos(s["ns"]) and n["edges"]["compile"] == n["edges"]["link"] == 1
                    and pos(n["edges"]["other"]) and pos(n["ms"]["link"]) and pos(n["ms"]["compile"])
                    and 0 < sum(n["ms"].values())*1000000 <= s["ns"]+2000000, "Ninja timing")
        if r["side"] in ("live", "checked"):
            session(r, doc["products"], checked, target, 201)
        else:
            require("report" not in r and r["close_ns"] == 0, "unexpected controller")
    return len(doc["runs"])*sum(sum(a["tests"].values()) for a in apps)


def check(source=None):
    info = json.loads((audit.RESULTS/"identity.json").read_text())
    data, extra = [read(k, info) for k in ("tasks", "tasks-checked")]
    require(data["edits"] == extra["edits"] and data["options"] == extra["options"], "different checked workload")
    if source:
        expected = [dict(kind=k, sha=digest(d)) for k,d in q.revisions(source.read_bytes())]
        require(data["edits"] == expected, "different QtConcurrent source")
    count = verify(data, False)+verify(extra, True)
    require(count == 920, "QtTest coverage")
    print(count, "passing QtTest incidents in 70 test runs (includes initialization and cleanup)")
    return summary(data)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--source", type=Path)
    check(cli.parse_args().source)
