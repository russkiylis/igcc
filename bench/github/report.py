#!/usr/bin/env python3
"""Regenerate the numeric dashboard summary from verified local evidence."""
import argparse
import json
import lzma
from hashlib import sha256
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

import check
import edits
import objects

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from igcc_bars import chart


def clean(base, project, plan, details):
    times = []
    for tag, folder in (("clean", "runs"), ("repeat", "repeat")):
        report = base / f"{project}-{tag}.json"
        if not report.exists():
            check.require(tag == "repeat", project)
            break
        data = json.loads(report.read_text())[project]
        for field, value in details.items():
            check.require(data[field] == value, (tag, project, field))
        pair = []
        warnings = []
        for driver in ("gcc", "igcc"):
            label = project + "-" + driver
            timing = check.timing(base / folder, label, plan)
            recorded, messages = check.diagnostics(base / folder, label)
            timing["logged"] = recorded
            check.require(data[driver] == timing, (project, tag, driver))
            check.require(recorded["cxx"] == details["languages"]["C++"]
                          and recorded["c"] == details["languages"]["C"], label)
            pair.append(timing["seconds"])
            warnings.append(messages)
        for i, key in enumerate(("only_gcc_warnings", "only_igcc_warnings")):
            check.require(sum((warnings[i] - warnings[1-i]).values()) == data[key], key)
        check.require(data["speedup"] == round(pair[0]/pair[1], 5), "ratio")
        times.append(pair)
    return times


def changes(base, project, three=False, focused=False):
    check.require(not focused or (three and project == "real"), "unexpected scope")
    prefix = project + ("-goals" if focused else "-three" if three else "")
    file = base / f"{prefix}-edits.json"
    if not file.exists():
        return {}
    data = json.loads(file.read_text())
    target = ["galleryexample", "contactlistexample"] if focused else "all"
    check.require(data["project"] == project and data["target"] == target, file)
    summary = edits.verify(data)
    logs = json.loads(lzma.decompress((base / f"{prefix}-logs.json.xz").read_bytes()))
    rows = data["triples" if three else "pairs"]
    drivers = edits.ALL if three else edits.GNU
    check.require(len(logs) == len(drivers) * len(rows), "wrong number of edit logs")
    for pair in rows:
        for sample in pair["samples"]:
            label = f"{pair['round']}-{pair['step']}-{sample['driver']}.log"
            text = logs[label]
            check.require(sha256(text.encode()).hexdigest() == sample["sha256"], label)
            files = re.findall(r"(?m)^\[\d+/\d+ [0-9.]+\] Building C(?:XX)? object (.*\.o)$", text)
            links = re.findall(r"(?m)^\[\d+/\d+ [0-9.]+\] Linking (.+)$", text)
            check.require(sorted(files) == sample["objects"] and links == sample["links"], label)
            stamps = re.findall(r"(?m)^\[\d+/\d+ ([0-9.]+)\] ", text)
            if stamps:
                check.require(float(stamps[-1]) * 1000 <= sample["ms"] + 2, (label, "clock"))
    result = {}
    for step in ("cpp", "qml", "header", "idle"):
        vals = summary[step]
        count, = {len(row["samples"][0]["objects"]) for row in rows if row["step"] == step}
        result[step] = [round(vals[d + "_ms"], 4) for d in drivers] + [count]
    if focused:
        reference = json.loads((base / "real-three-edits.json").read_text())
        compare_scopes(reference, data)
        return dict(focused=result)
    if three:
        return dict(triples=result)
    return dict(edits=result, edits_rounds=data["rounds"])


def compare_scopes(reference, other):
    """Only compare the graph traversal cost when the actual compile/link steps agree."""
    def work(data):
        return [(r["step"], r["round"], sample["driver"], sample["objects"], sorted(sample["links"]))
                for r in data["triples"] for sample in r["samples"]]
    check.require(reference["target"] == "all" and other["target"] == ["galleryexample", "contactlistexample"]
                  and work(reference) == work(other), "different build steps for narrowed targets")


def clang_run(base, project, plan, info):
    """Match the language, targets and sources. Preserve different vendor flags."""
    label = project + "-clang"
    if not (base / "runs" / (label + "-build.time")).is_file():
        return {}
    other, counts, checksum = check.plan(base / "plans", project, "clang")
    check.require(plan.keys() == other.keys() and all(plan[k][:2] == other[k][:2] for k in plan),
                  "Clang source or target mismatch")
    elapsed = check.timing(base / "runs", label, other)
    logged, _ = check.diagnostics(base / "runs", label)
    check.require(logged["cxx"] == counts["languages"]["C++"]
                  and logged["c"] == counts["languages"]["C"], label)
    return dict(clang=elapsed["seconds"], clang_plan_sha256=checksum,
                clang_warnings=logged["warnings"], clang_options=counts["optimization"],
                gnu_options=info["optimization"])


def tests(base, project):
    if project != "real" or not (base / "tests").is_dir():
        return {}
    status = []
    for driver in edits.ALL:
        if driver == "clang" and not any((base / "tests").glob("clang.xml*")):
            continue
        root = ET.fromstring(check.read(base / "tests" / (driver + ".xml")))
        cases = root.findall(".//testcase")
        check.require(len(cases) == 24, "sample size")
        status.append({c.get("name"): c.get("status") == "run" and not any(
            c.find(tag) is not None for tag in ("failure", "error", "skipped")) for c in cases})
    check.require(len(status[0]) == 24 and all(s.keys() == status[0].keys() for s in status), "test names")
    out = dict(checks=24, passed=sum(status[0][k] and status[1][k] for k in status[0]))
    if len(status) == 3:
        out["clang_passed"] = sum(status[2].values())
    return out


def generate(base):
    results = {}
    for project in ("real", "ide"):
        if not (base / f"{project}-clean.json").exists():
            continue
        plan, info = check.pair(base / "plans", project)
        results[project] = row = dict(commands=len(plan), qml=info["classes"]["qmlcache"],
                                      sources=info["classes"]["source"],
                                      clean=clean(base, project, plan, info))
        row.update(changes(base, project), **tests(base, project))
        row.update(clang_run(base, project, plan, info))
        row.update(changes(base, project, three=True))
        if project == "real" and "triples" in row:
            row.update(changes(base, project, three=True, focused=True))
        check.require("clang" in row or not {"triples", "clang_passed"}.intersection(row),
                      "Clang test without build evidence")
        raw = base / (project+"-objects.json.xz")
        if raw.exists():
            counts = objects.verify(raw, plan, info)
            row.update(identical=counts["identical"], replayed=counts["identical_after_replay"],
                       different=counts["different"], untested=counts["untested"])
        first = json.loads((base / f"{project}-clean.json").read_text())[project]
        if not (first["only_igcc_warnings"] or first["only_gcc_warnings"]):
            row["warnings"] = first["gcc"]["logged"]["warnings"]
    check.require(results, "No completed pairs")
    if (base / "shaders.json.xz").is_file():
        shaders = json.loads(lzma.decompress((base / "shaders.json.xz").read_bytes()))
        data = shaders["real-gcc"]
        check.require(data == shaders["real-igcc"] and len(data) == 309
                      and all(entry[0] >= 1 for entry in data.values()), "shader replay")
    return results


def target_chart(row):
    groups = []
    for field, name in (("triples", "Ninja all"), ("focused", "Ninja galleryexample contactlistexample")):
        totals = [sum(row[field][step][d] for step in ("cpp", "qml", "header"))/1000 for d in range(3)]
        groups.append((name, "Same compile and link jobs", totals))
    return chart("Qt 6.8.2   /   Which targets to rebuild",
                 "Ryzen 5 3600   ·   Sum of three edit medians   ·   Six trials per edit   ·   PCH and ccache off",
                 groups, "One scale in seconds. Qt uses different Debug optimization flags with Clang.",
                 common_scale=True)


def qt_chart(row):
    check.require(row["gnu_options"] == {"-Og": 8686, "-O0": 4, "-O3": 1}
                  and row["clang_options"] == {"default": 8686, "-O0": 4, "-O3": 1}, "Qt flags")
    groups = [("Clean build", "8,691 objects", [*row["clean"][0], row["clang"]])]
    if "triples" in row:
        for key, title in (("cpp", "C++ edit"), ("qml", "QML edit"), ("header", "Header edit")):
            groups.append((title, "Median of six runs", [x/1000 for x in row["triples"][key][:3]]))
    return chart("igcc   /   Qt 6.8.2", "Ryzen 5 3600   ·   Ninja -j10   ·   mold   ·   Debug   ·   PCH, unity and ccache off",
                 groups, "One clean run each. For 8,686 objects Qt sets -Og for GCC and igcc. Clang uses its default.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--write", action="store_true")
    opts = ap.parse_args()
    folder = Path(__file__).resolve().parents[2] / "releases/0.4.0/github"
    data = generate(folder)
    generated = json.dumps(data, sort_keys=True, indent=2) + "\n"
    figure = qt_chart(data["real"])
    out = folder / "summary.json"
    if opts.write:
        tmp = out.with_suffix(".new")
        tmp.write_text(generated)
        tmp.replace(out)
        (folder / "qt.svg").write_text(figure)
    else:
        check.require(out.read_text() == generated, "summary.json is stale")
        check.require((folder / "qt.svg").read_text() == figure, "qt.svg is stale")
    if "focused" in data["real"]:
        targets = target_chart(data["real"])
        if opts.write:
            (folder / "qt-targets.svg").write_text(targets)
        else:
            check.require((folder / "qt-targets.svg").read_text() == targets, "stale target chart")
    print(generated, end="")
