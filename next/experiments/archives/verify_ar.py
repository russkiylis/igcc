#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify an archive-tool comparison and summarize each measured part of the linked build."""
import gzip
import json
from pathlib import Path
from statistics import median
import sys

import timing_ar
from timing_ar import HERE, LIBRARY, ORDERS, TOOLS, digest, edits, prefixes, require, totals
sys.path.insert(0, str(HERE.parents[1]/"launch"))
import audit
from audit import compiler, pos, sha


def read():
    archive = (HERE/"results/timing.json.gz").read_bytes()
    require(digest(archive) == "689393f9eaea99cf0eee61ad0cf2f720dbbbf6df4209ed21bd6911690b771eac",
            "changed timing report")
    data = gzip.decompress(archive)
    require(not audit.PRIVATE.search(data), "private field")
    return json.loads(data)


def verify(doc):
    info = json.loads((audit.RESULTS/"identity.json").read_text())
    audit.identity(info)
    require(doc["engine"] == compiler(info["cc1plus"]) and doc["client"] == info["client"]
            and doc["reference"] == compiler(audit.REF), "compiler changed")
    require(doc["format"] == 1 and doc["mode"] == "balanced" and doc["jobs"] == 2
            and doc["source"] == prefixes.ARCHIVE_SHA and doc["options"] == timing_ar.FLAGS
            and doc["options"] == json.loads(audit.read("edits-sdktool"))["options"]
            and doc["harness"] == digest(Path(timing_ar.__file__).read_bytes())
            and doc["launch"] == digest(Path(edits.__file__).read_bytes()), "measurement inputs")
    require(set(doc["tools"]) == set(TOOLS), "tools")
    for side, pair in doc["tools"].items():
        require(len(pair) == 2 and all(sha(t["binary"]) for t in pair)
                and all(("GNU" if side == "gnu" else "LLVM") in t["version"] and
                        ("2.44" if side == "gnu" else "19.1.7") in t["version"] for t in pair), "archiver")
    members = doc["members"]
    require(len(members) == len({Path(p).name for p in members}) == 23, "member count")
    apps = doc["products"]
    require(len({a["members"] for a in apps}) == 17 and all(sha(a["members"]) for a in apps),
            "unchanged member bytes")
    for app in apps:
        require(sorted(k for k in app["objects"] if k.startswith("CMakeFiles/sdktoolLib.dir/")) == sorted(members),
                "different archive inputs")
    keys = [edits.fingerprint(app) for app in apps]
    require([row["side"] for row in doc["runs"]] == [s for group in ORDERS for s in group], "pair order")
    containers = {}
    for row in doc["runs"]:
        checks = row["steps"]
        require([s["products"] for s in checks] == keys, "different program, objects or member bytes")
        snapshots = [s["archive"] for s in checks]
        require(containers.setdefault(row["side"], snapshots) == snapshots, "unstable container")
        # Restore the individual container hashes. The edit verifier checks the
        # complete program, all dependencies and the single changed member.
        products = [dict(a, archives={LIBRARY:k}) for a, k in zip(apps, snapshots)]
        audit.edit_plan(dict(doc, project="sdktool", products=products))
        require(pos(row["close_ns"]), "missing session exit")
        audit.session(row["report"], "sdktool", False, [r["ns"] for r in checks], products, True)
        for i, step in enumerate(checks):
            edges, times = step["ninja"]["edges"], step["ninja"]["ms"]
            require(edges["link"] == edges["archive"] == 1 and edges["compile"] == (1 if i else 25),
                    "different build graph")
            require(all(pos(times[k]) for k in ("compile", "archive", "link")) and all(map(pos, times.values()))
                    and 0 < sum(times.values())*1000000 <= step["ns"]+2000000, "Ninja clock")
    return sum(a == b for a, b in zip(containers["gnu"], containers["llvm"]))


def summary(doc):
    values = {}
    for side in TOOLS:
        values[side] = [median(v) for v in zip(*(totals(row) for row in doc["runs"] if row["side"] == side))]
        print(side, "clean, edits, archive, link", *[round(v, 4) for v in values[side]])
    print("ratios", *[round(a/b, 4) for a, b in zip(values["gnu"], values["llvm"])])
    return values


if __name__ == "__main__":
    data = read()
    count = verify(data)
    print("byte-identical archive containers out of 17:", count)
    require(count == 17, "published archive identity count")
    summary(data)
