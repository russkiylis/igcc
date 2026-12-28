#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Recompute the timings, accepted edits, source refreshes and output equality."""
from argparse import ArgumentParser
from collections import Counter
import gzip
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import app
import invalidate
import timing
from branch import HERE, digest, require
from source_edits import EDITS, identity

RESULTS = HERE/"results"
EMPTY = digest(b"")
REFERENCE, = (s.split()[0] for s in (HERE.parents[1]/"results/validation/amd64/build-info").read_text().splitlines()
              if s.endswith("  cc1plus"))


def positive(n):
    return type(n) is int and n > 0


def sha(s):
    return isinstance(s, str) and len(s) == 64 and set(s) <= set("0123456789abcdef")


def valid(doc, keys):
    return all(sha(doc.get(k)) for k in keys.split())


def engine(h):
    return dict(target="x86_64-linux-gnu", cc1plus=h)


def history(row):
    require(all(positive(row[k]) for k in ("path_bytes", "dirs", "hits", "misses")), "include observations")
    require(row["hits"]+row["misses"]+row["dirs"] <= 65536 and row["path_bytes"] <= 8388608, "limit")


def check_build(row, filename, child):
    require(positive(row["ns"]) and positive(row["size"]) and row["status"] == 0
            and valid(row, "obj deps stderr") and row["file"] == filename and row["obj"] != EMPTY
            and row["deps"] != EMPTY, "object")
    if child:
        check_child(row)


def check_child(row):
    require(all(positive(row[k]) for k in ("frontend_ns", "assemble_ns", "maxrss_kib"))
            and row["frontend_ns"]+row["assemble_ns"] == row["ns"], "worker timing")


def signature(row):
    return tuple(row[k] for k in ("obj", "deps", "stderr", "size"))


def transition(item):
    require(item["status"] == 0 and all(positive(item[k]) for k in ("ns", "rss_kib", "tokens")), "child state")
    history(item["search"])


def edits(doc, known=None):
    require(doc["jobs"] == 1 and doc["archive"] == app.prefixes.ARCHIVE_SHA
            and set(doc["files"]) == set(EDITS) and sha(doc["options"]), "replay inputs")
    ref = doc["root"]
    history(ref["search"])
    require(all(positive(ref[k]) for k in ("tokens", "rss_kib", "ns")), "first checkpoint")
    for k in ("initial", "final"):
        check_build(doc[k], "addcmakeoperation.cpp", True)
    require(signature(doc["initial"]) == signature(doc["final"]), "root state drift")
    for i, name in enumerate(EDITS):
        r = doc["files"][name]
        if known:
            require(all(r[k] == v for k, v in known[name].items()), "archive edits")
        require(valid(r, "header source") and positive(r["cut"]) and positive(r["leave_ns"]), "source")
        transition(r["promotion"])
        require(r["promotion"]["tokens"] > ref["tokens"] and len(r["rows"]) == 4, "edit boundary")
        order = ["control", "edit"] if i % 2 == 0 else ["edit", "control"]
        require(r["order"] == order and [x["change"] for x in r["rows"]] == ["wording", "logging", "status", "amend"],
                "edit sequence")
        for j, item in enumerate(r["rows"]):
            require(item["source"] == r["edits"][item["change"]] and sha(item["source"])
                    and item["order"] == (order if not j % 2 else order[::-1]), "order")
            for side in order:
                check_build(item[side], name, side == "edit")
            require(signature(item["control"]) == signature(item["edit"]), "edit output")
        require(len({x["control"]["obj"] for x in r["rows"]}) == 4, "repeated object")
        for field in ("again", "released"):
            check_build(r[field], name, field == "again")
            require(signature(r[field]) == signature(r["rows"][-1]["edit"]), "return to shared compiler")
        timing.show(name, r)
    return timing.totals(doc)


def rejected(r, text):
    require(r["status"] == 125 and r["obj"] is None and
            r["stderr"] == digest(("igcc-resume: "+text+"\n").encode()), "stale session")


def boundaries(doc):
    require(doc["script"] == digest((HERE/"invalidate.py").read_bytes())
            and doc["levels"].keys() == set(invalidate.LEVELS), "edge cases")
    outcomes = Counter()
    for cases in doc["levels"].values():
        require([r["name"] for r in cases] == list(invalidate.SCENARIOS), "incomplete corpus")
        for row in cases:
            k = row["name"]
            rule, status = invalidate.SCENARIOS[k]
            outcomes[rule] += 1
            new = row["edited"]
            require(row["initial"]["status"] == 0 and valid(row["initial"], "obj deps stderr")
                    and new["status"] == status and sha(new["stderr"]), "direct status")
            if status:
                require(new["stderr"] != EMPTY and new["obj"] is None, "bad negative control")
            else:
                require(valid(new, "obj deps"), "new object")
            if k not in ("irrelevant", "body-warning", "original-private", "pch-appears"):
                require(new["obj"] != row["initial"]["obj"], "edit without effect")
            if rule == "ok":
                require(new == row["resumed"], "edit differs")
            elif rule == "source":
                rejected(row["resumed"], "input changed before boundary or unreadable")
            else:
                rejected(row["resumed"], "include search changed")
            if k in ("same-mtime", "atomic", "removed", "optional", "shadow", "new-directory",
                     "retarget", "original-private", "pch-appears"):
                rejected(row["root"], "include search changed")
            else:
                require(row["root"] == row["root_direct"], "changed root product")
    print("header and edit changes", dict(outcomes))


def build_outputs(row):
    require(positive(row["ns"]) and valid(row, "binary help") and row["binary"] != EMPTY and row["help"] != EMPTY,
            "linked application")
    require(set(row["archives"]) == {"lib/qtcreator/libsdktoolLib.a"}
            and all(sha(h) and h != EMPTY for h in row["archives"].values()), "library")
    require(len(row["objects"]) == 25 and sum(k.endswith("/mocs_compilation.cpp.o") for k in row["objects"]) == 2
            and all(valid(v, "obj deps") and v["count"] > 1 for v in row["objects"].values()), "build objects")


def complete(doc, index, raw):
    from build_app import PLAIN
    require(doc["jobs"] == 2 and doc["pch"] is doc["unity"] is False and doc["archive"] == app.prefixes.ARCHIVE_SHA
            and sha(doc["options"]) and len(doc["rounds"]) == 4, "CMake settings")
    require(doc["variants"] == {name: engine(h) for name, h in dict(
        plain=PLAIN, release=REFERENCE, direct=index["cc1plus"], shared=index["cc1plus"]).items()}, "CMake engines")
    require(set(doc["sources"]) == set(EDITS), "files")
    for file, src in doc["sources"].items():
        require(all(raw["files"][file][k] == v for k, v in src.items()), "matched inputs")
    baseline = doc["rounds"][0]["plain"]
    expected = [(k, step) for k in EDITS for step in ("wording", "logging", "status", "amend")]
    for r, order in zip(doc["rounds"], app.ORDER):
        require(r["order"] == order and set(r) == {*order, "order"}, "balanced comparisons")
        for name in order:
            shared = name == "shared"
            cur = r[name]
            app.same(baseline, cur)
            require([(e["file"], e["change"]) for e in cur["edits"]] == expected, "actual edits")
            require(positive(cur["close_ns"]) if shared else cur["close_ns"] == 0, "teardown")
            prev = cur["cold"]
            build_outputs(prev)
            calls = prev["events"]
            require(len(calls) == (17 if shared else 0) and len(set(x["target"] for x in calls)) == len(calls),
                    "clean build coverage")
            lanes = {}
            for call in calls:
                check_child(call)
                require(prev["objects"][call["target"]]["obj"] == call["obj"], "cold output")
                slot = call["lane"]
                if slot not in lanes:
                    require(positive(call["setup_ns"]) and positive(call["rss_kib"]), "cold parent")
                    history(call["search"])
                    lanes[slot] = call["setup_ns"]
                else:
                    require("setup_ns" not in call, "duplicated setup")
                lanes[slot] += call["ns"]
            if shared:
                require(set(lanes) == {0, 1} and max(lanes.values()) <= prev["ns"], "two slots")
            for i, edit in enumerate(cur["edits"]):
                build_outputs(edit)
                f = edit["file"]
                target = edit["target"]
                require(target.endswith("/"+f+".o") and doc["sources"][f]["edits"][edit["change"]] == edit["source"],
                        "edited source")
                app.check_step(prev, edit, target)
                require(("event" in edit) == shared, "missing child")
                if shared:
                    ev = edit["event"]
                    check_child(ev)
                    require(ev["target"] == target and ev["file"] == f and ev["obj"] == edit["objects"][target]["obj"]
                            and ("promotion" in ev) == (i % 4 == 0) and ev["lane"] == 0, "worker request")
                    require(("leave_ns" in ev) == (i > 0 and i % 4 == 0), "switch")
                    if i % 4 == 0:
                        transition(ev["promotion"])
                    require(ev["ns"]+ev.get("leave_ns", 0)+ev.get("promotion", {}).get("ns", 0) <= edit["ns"],
                            "time excludes setup")
                prev = edit
    app.show(doc)


def verify(source=None, archive=None):
    index = json.loads((RESULTS/"identity.json").read_text())
    require(index["format"] == 1 and valid(index, "before_bolt cc1plus profdata fdata")
            and index["cc1plus"] not in (REFERENCE, index["before_bolt"]), "engine identity")
    if source:
        sys.path.insert(0, str(HERE))
        import generate
        with TemporaryDirectory() as tmp:
            dest = Path(tmp)
            generate.generate(source, dest)
            require({p.name: digest(p.read_bytes()) for p in dest.glob("*.cc")} == index["units"], "source build")
    require(index["inputs"] == {k: digest((HERE/k).read_bytes()) for k in (
        "build", "watch.mk", "generate.py", "request.inc", "inputs.inc", "deeper.inc")}, "implementation")
    require(set(index["units"]) == {"incpath.cc", "parser.cc", "files.cc", "mkdeps.cc", "lex.cc", "macro.cc"}
            and all(sha(h) for h in index["units"].values()), "translation units")
    require(set(index["reports"]) == {"timing", "invalidate", "app"}, "report list")
    known = None
    if archive:
        with TemporaryDirectory() as tmp:
            src = app.extract(Path(tmp).resolve(), archive)
            known = {name: identity(src/name) for name in EDITS}
    docs = {}
    for k in ("timing", "invalidate", "app"):
        payload = gzip.decompress((RESULTS/(k+".json.gz")).read_bytes())
        require(digest(payload) == index["reports"][k], "changed reports")
        docs[k] = d = json.loads(payload)
        require(d["format"] == 1, "format")
        if k != "app":
            require(d["compiler"] == engine(index["cc1plus"]) and d["reference"] == engine(REFERENCE), "controls")
        if k != "invalidate":
            require(d["scripts"] == {p: digest((HERE/p).read_bytes()) for p in (k+".py", "source_edits.py", "branch.py")},
                    "harness")
    require(docs["app"]["sources"] == {k: {field: v[field] for field in ("cut", "edits", "source", "header")}
            for k, v in docs["timing"]["files"].items()}, "cross-check editing inputs")
    edits(docs["timing"], known)
    boundaries(docs["invalidate"])
    complete(docs["app"], index, docs["timing"])


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--source", type=Path)
    cli.add_argument("--archive", type=Path)
    args = cli.parse_args()
    verify(args.source, args.archive)
