#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Recheck the packaged lab2 evidence without the projects, Qt or a running session."""
from argparse import ArgumentParser
from collections import Counter
import gzip
import json
from pathlib import Path
import re
from statistics import median
import sys
from tempfile import TemporaryDirectory

import edits
from projects import GROUPS, ORDERS, PIN, ROOT, digest, prefixes, qml, require
from build_app import PLAIN

RESULTS = ROOT/"results"
VERSION = "0.5.1~lab2"
REF, = (s.split()[0] for s in (ROOT.parent/"results/validation/amd64/build-info").read_text().splitlines()
        if s.endswith("  cc1plus"))
FILES = ("build engine.py client.c environment.inc session.py workers.py routes.py entry.py igcc-lab "
         "package source rebuild test_routes.py smoke.py README.md").split()
TARGETS = {"sdktool": 25, "controls": 70}
PRIVATE = re.compile(rb"/(?:home|Users|work|tmp|Volumes)/|ssh-(?:ed25519|rsa)|ecdsa-sha2-|192\.168\.|\"(?:cwd|command|env|argv)\"")


def read(name):
    return gzip.decompress((RESULTS/(name+".json.gz")).read_bytes())


def sha(s):
    return isinstance(s, str) and bool(re.fullmatch("[0-9a-f]{64}", s))


def pos(n):
    return type(n) is int and n > 0


def compiler(h):
    return dict(target="x86_64-linux-gnu", cc1plus=h)


def scripts(names):
    return {p: digest((ROOT/p).read_bytes()) for p in names}


def identity(info, source=None):
    require(info["format"] == 1 and info["version"] == VERSION and info["reference"] == REF
            and info["inputs"] == scripts(FILES), "release inputs")
    require(all(sha(info[k]) for k in ("before_bolt", "profdata", "fdata", "cc1plus", "client"))
            and info["cc1plus"] not in (PLAIN, REF, info["before_bolt"]), "release engine")
    base = json.loads((ROOT.parent/"experiments/qml/results/identity.json").read_text())
    require(base["profdata"] == info["profdata"] and base["fdata"] == info["fdata"]
            and set(base["units"]) == set(info["units"]) and len(info["units"]) == 6
            and [k for k, v in base["units"].items() if info["units"][k] != v] == ["macro.cc"],
            "GCC source delta")
    require(set(info["assets"]) == {"igcc-lab_0.5.1.lab2_amd64"+s for s in (".deb", "_source.tar.xz")}
            and all(map(sha, info["assets"].values())), "asset checksums")
    if source:
        sys.path.insert(0, str(ROOT))
        import engine
        with TemporaryDirectory() as where:
            out = Path(where)
            engine.generate(source, out)
            require({p.name: digest(p.read_bytes()) for p in out.glob("*.cc")} == info["units"], "transformation")


def demo(doc, engine, *, version=VERSION):
    require(doc["compiler"] == compiler(engine) and doc["reference"] == compiler(REF)
            and doc["version"] == version and doc["format"] == doc["jobs"] == 1
            and doc["files"] == 6 and doc["mode"] == "nested" and doc["refusals"] == 0
            and len(doc["source_sha256"]) == 12 and all(map(sha, doc["source_sha256"])), "six-file demo")

    def signatures(block):
        rows = block["rows"]
        require(len(rows) == 6 and all(pos(v["ns"]) and pos(v["size"]) and not v["status"]
                and v["stderr"] == digest(b"") and sha(v["obj"]) and sha(v["deps"]) for v in rows)
                and len({v["deps"] for v in rows}) == 6
                and sum(v["ns"] for v in rows)+block.get("setup_ns", 0) <= block["ns"], "demo compiles")
        return [(v["obj"], v["deps"], v["size"]) for v in rows]

    expected = signatures(doc["released"])
    pairs = doc["pairs"]
    require([p["order"] for p in pairs] == [["direct", "shared"], ["shared", "direct"]], "demo order")
    for p in pairs:
        for side in p["order"]:
            require(signatures(p[side]) == expected, "demo product mismatch")
        b = p["shared"]
        require(pos(b["setup_ns"]) and not b["refusals"]
                and all(r["ns"] == r["frontend_ns"]+r["assemble_ns"] for r in b["rows"]), "demo parser")
    a, b = [median(p[k]["ns"] for p in pairs) for k in ("direct", "shared")]
    require((a, b, a/b) == (doc["direct_ns"], doc["shared_ns"], doc["ratio"]), "demo totals")


def inputs(doc, info):
    project = doc["project"]
    require(doc["format"] == 1 and doc["jobs"] == 2 and doc["source"] ==
            (prefixes.ARCHIVE_SHA if project == "sdktool" else PIN) and sha(doc["options"]), "CMake inputs")
    require(doc["engine"] == compiler(info["cc1plus"]) and doc["client"] == info["client"]
            and doc["reference"] == compiler(REF), "tested executables")
    return project


def product(item, project):
    rows = item["objects"]
    require(len(rows) == TARGETS[project] and sha(item["binary"]), "application size")
    for k, v in rows.items():
        require(not k.startswith("/") and ".." not in Path(k).parts and k.endswith(".cpp.o")
                and sha(v["obj"]) and sha(v["deps"]) and pos(v["count"]), "object and dependencies")
    if project == "sdktool":
        require(item["archives"] and all(sha(v) for v in item["archives"].values()) and sha(item["help"]),
                "sdktool output")
    else:
        expected = {"probe_"+k[:-4]+"_qml.cpp" for k in qml.manifest()}
        require(set(item["generated"]) == expected and all(map(sha, item["generated"].values()))
                and sha(item["probe"]), "Qt resources")


def session(report, project, checked, times, products, interactive):
    require(report["format"] == 1 and report["version"] == VERSION and report["jobs"] == 2
            and report["minimum"] == 3 and report["check"] is checked and report["interactive"] is interactive
            and pos(report["close_ns"]) and len(report["steps"]) == len(times) == len(products), "session")
    n = GROUPS[project]
    for index, (s, wall, app) in enumerate(zip(report["steps"], times, products)):
        count = 1 if index else n
        require(s["status"] == 0 and s["groups"] == 1 and s["candidates"] == n and s["served"] == count
                and s["reused"] == (1 if index else count-2) and s["verified"] == (count if checked else 0)
                and s["launched"] == s["direct"]+count and s["direct"] >= 0
                and (index or s["launched"] == TARGETS[project]) and s["results"] == dict(shared=count),
                ("session counters", index))
        require(pos(wall) and 0 < s["plan_ns"] < s["ns"] <= wall, "session clock")
        events = s["events"]
        require(len(events) == len({e["id"] for e in events}) == count, "event coverage")
        setups = [e for e in events if "setup_ns" in e]
        require(sorted(e["slot"] for e in setups) == ([] if index else [0, 1]), "parser slots")
        for e in setups:
            require(all(pos(e[k]) for k in ("setup_ns", "tokens", "rss_kib"))
                    and all(pos(e["search"][k]) for k in ("path_bytes", "hits", "dirs", "misses")),
                    "parser observations")
        hashes = Counter(v["obj"] for v in app["objects"].values())
        for e in events:
            require(re.fullmatch("[0-9a-f]{16}", e["id"]) and e["slot"] in (0, 1) and e["result"] == "shared"
                    and e["mode"] == ("nested" if project == "sdktool" else "qml")
                    and e["body"] is bool(index and project == "sdktool"), "parser event")
            require(e["frontend_ns"]+e["assemble_ns"] == e["trial_ns"] and pos(e["frontend_ns"])
                    and pos(e["assemble_ns"]) and pos(e["maxrss_kib"])
                    and e["trial_ns"]+e.get("setup_ns", 0)+e.get("check_ns", 0) <= e["ns"] <= s["ns"],
                    "compiler clock")
            require(("check_ns" in e) is checked and ("object" in e) is checked, "check state")
            if checked:
                hashes[e["object"]] -= 1
                require(pos(e["check_ns"]) and hashes[e["object"]] >= 0, "checked output")


def clean(doc, info, name, opt, checked):
    project = inputs(doc, info)
    require(project == name and doc["opt"] == opt and doc["mode"] == ("checked" if checked else "balanced")
            and doc["scripts"] == scripts(("projects.py", "smoke.py")), "clean benchmark")
    order = ["default", "checked"] if checked else [s for pair in ORDERS for s in pair]
    require([r["side"] for r in doc["runs"]] == order, "clean order")
    app = doc["products"]
    product(app, project)
    fingerprint = edits.fingerprint(app)
    for trial in doc["runs"]:
        require(pos(trial["ns"]) and fingerprint == trial["products"], "different application")
        if trial["side"] != "default":
            session(trial["report"], project, checked, [trial["ns"]], [app], False)
        else:
            require("report" not in trial, "direct build with active session")
    if not checked:
        a, b = [median(t["ns"] for t in doc["runs"] if t["side"] == v) for v in ORDERS[0]]
        print(f"{project} -O{opt}  ig++ {a/1e9:.3f} s  lab {b/1e9:.3f} s  {a/b:.3f}x")


def edit_plan(doc):
    items = doc["edits"]
    sdk = doc["project"] == "sdktool"
    files = edits.EDITS if sdk else edits.CONTROLS
    sequence = ("wording", "logging", "status", "amend") if sdk else ("1", "2")
    require([(s["file"], s["change"]) for s in items] == [(k, c) for k in files for c in sequence]
            and len({s["source"] for s in items}) == len(items) and all(sha(s["source"]) for s in items),
            "ordered edits")
    if sdk:
        data = ROOT.parent/"experiments/watch/results/app.json.gz"
        previous = json.loads(gzip.decompress(data.read_bytes()))["sources"]
        require(doc["original"] == {k: previous[k]["source"] for k in files}
                and all(s["source"] == previous[s["file"]]["edits"][s["change"]] for s in items),
                "C++ edit hashes")
    else:
        hashes = qml.manifest()
        require(doc["original"] == {k: hashes[k] for k in files}, "QML inputs")
    apps = doc["products"]
    require(len(apps) == len(items)+1 and len({a["binary"] for a in apps}) == len(apps), "linked edits")
    for i, app in enumerate(apps):
        product(app, doc["project"])
        if i:
            edit = items[i-1]
            require(edit["changed"] == edits.product_change(apps[i-1], app, edit["file"]), "changed outputs")
    return [edits.fingerprint(a) for a in apps]


def interactive(doc, info, name, checked=False):
    project = inputs(doc, info)
    require(project == name and doc["opt"] == 0 and doc["mode"] == ("checked" if checked else "balanced")
            and doc["harness"] == digest((ROOT/"edits.py").read_bytes()), "edit benchmark")
    if not checked:
        require(doc["plain"] == compiler(PLAIN), "unmodified GCC")
    order = ["checked"] if checked else [s for group in edits.ORDERS for s in group]
    require([r["side"] for r in doc["runs"]] == order, "edit run order")
    keys = edit_plan(doc)
    for trial in doc["runs"]:
        rows = trial["steps"]
        require([r["products"] for r in rows] == keys, "different edited application")
        for i, row in enumerate(rows):
            data, ns = row["ninja"], row["ns"]
            counts, durations = data["edges"], data["ms"]
            require(pos(ns) and all(map(pos, counts.values())) and all(map(pos, durations.values()))
                    and set(durations) <= {"compile", "link", "archive", "other", "gap", "overlap"}
                    and 0 < sum(durations.values())*1000000 <= ns+2000000, "Ninja clock")
            require(counts["link"] == 1 and counts["compile"] >=
                    (len(doc["edits"][i-1]["changed"]) if i else TARGETS[project]), "Ninja commands")
        if trial["side"] in ("live", "checked"):
            require(pos(trial["close_ns"]), "session shutdown")
            session(trial["report"], project, checked, [r["ns"] for r in rows], doc["products"], True)
        else:
            require(trial["close_ns"] == 0 and "report" not in trial, "unexpected session")
    if not checked:
        for side in edits.SIDES:
            runs = [r for r in doc["runs"] if r["side"] == side]
            cold = median(r["steps"][0]["ns"] for r in runs)
            total = median(sum(v["ns"] for v in r["steps"][1:]) for r in runs)
            print(f"{project} {side}  startup + build {cold/1e9:.3f} s  {len(keys)-1} edits {total/1e9:.3f} s")


def rebuild(doc, info):
    require(doc["format"] == 1 and doc["source"] == "sha256:"+info["assets"]["igcc-lab_0.5.1.lab2_amd64_source.tar.xz"]
            and doc["units"] == info["units"] and doc["client"] == info["client"]
            and all(sha(doc[k]) for k in ("cc1plus", "before_bolt", "deb")), "source rebuild")
    require(doc["same_cc1plus"] is (doc["cc1plus"] == info["cc1plus"])
            and doc["same_deb"] is (doc["deb"] == info["assets"]["igcc-lab_0.5.1.lab2_amd64.deb"]),
            "rebuild identity")
    demo(doc["demo"], doc["cc1plus"])
    require(len(doc["smoke"]) == 2, "smoke tests")
    for run in doc["smoke"]:
        require(run[-1] == "checked 7 interactive builds, unassisted and fast builds"
                and sum("Enter to rebuild" in line for line in run) == 7
                and all("  "+key+"  1" in run for key in ("changed search", "time macro", "diagnostic")),
                "application recovery")
    print("same source units and launcher, same cc1plus:", doc["same_cc1plus"], "same deb:", doc["same_deb"])


def paired(measured, checked, edits_enabled):
    # Each series has its own temporary build tree. Normalized configuration
    # and source changes can be compared across trees. Absolute-path-sensitive
    # products are compared within a tree, including the --check compiles.
    keys = ["options", "source", "project", "opt", "engine", "client", "reference", "jobs"]
    if edits_enabled:
        keys += ["original", "edits", "harness"]
    require(all(measured[k] == checked[k] for k in keys), "verification covers a different workload")
    results = checked["runs"][-1]["report"]["steps"]
    number = GROUPS[measured["project"]]+(len(measured["edits"]) if edits_enabled else 0)
    require(sum(r["verified"] for r in results) == number, "incomplete comparison")
    return number


def verify(source):
    info = json.loads((RESULTS/"identity.json").read_text())
    identity(info, source)
    names = {"demo", "rebuild", "languages", "clock", "sdktool", "controls", "checked-sdktool", "checked-controls",
             "edits-sdktool", "edits-controls", "verify-sdktool", "verify-controls"}
    require({p.name[:-8] for p in RESULTS.glob("*.json.gz")} == set(info["reports"]) == names, "report list")
    data = {}
    for key in names:
        content = read(key)
        require(digest(content) == info["reports"][key] and not PRIVATE.search(content), "report "+key)
        data[key] = json.loads(content)
    demo(data["demo"], info["cc1plus"])
    rebuild(data["rebuild"], info)
    sys.path.insert(0, str(ROOT))
    import languages
    lang = data["languages"]
    require(lang["engine"] == compiler(info["cc1plus"]) and lang["client"] == info["client"]
            and lang["reference"] == compiler(REF) and lang["report"]["version"] == VERSION, "dialect engine")
    languages.check(lang)
    import test_clock
    test_clock.check(data["clock"])
    require(all(row["report"]["version"] == VERSION for row in data["clock"]["series"]), "clock engine")
    verified = 0
    for project, opt in (("sdktool", 0), ("controls", 3)):
        clean(data[project], info, project, opt, False)
        clean(data["checked-"+project], info, project, opt, True)
        interactive(data["edits-"+project], info, project)
        interactive(data["verify-"+project], info, project, checked=True)
        verified += paired(data[project], data["checked-"+project], False)
        verified += paired(data["edits-"+project], data["verify-"+project], True)
    require(verified == 186, "wrong number of checked compilations")
    print(len(info["reports"]), "reports verified,", verified, "checked compilations in project tests")


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--source", type=Path, help="also regenerate all six files from the prepared GCC tree")
    verify(cli.parse_args().source)
