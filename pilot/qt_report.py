#!/usr/bin/env python3
"""Recheck and summarize qt_trial.py recordings locally, including sensitivity to individual pairs."""
from argparse import ArgumentParser
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from math import isfinite
from pathlib import Path
import re
from statistics import median
import sys

if __package__:
    from . import qt_trial as trial
else:
    import qt_trial as trial


RELEASE = trial.ROOT/"releases/0.4.0"
SIDES = ("gcc", "igcc")
CACHE = ("cache_miss", "direct_cache_hit", "preprocessed_cache_hit")
# expected.txt is inside the source tree and changes with every non-idle edit.
CHANGED = dict(clean=0, idle=0, local=2, undo=2, spread=5, private=2, public=2)
VERSIONS = {"gcc", "g++", "igcc", "ig++", "ninja", "cmake", "readelf", "ctest", "mold", "ld.mold",
            "ccache", "package"}
require = trial.require


def unique(pairs):
    require(len(dict(pairs)) == len(pairs), "duplicate JSON field")
    return dict(pairs)


def times(rows, field, combine):
    return [combine(r[side][field] for r in rows) for side in SIDES]


def expected(rows, clean=False):
    """Recompute the pilot's summary using raw timings, never rounded pair ratios."""
    op, key = (median, "median_ms") if clean else (sum, "total_ms")
    gcc, igcc = times(rows, "wall_ms", op)
    result = dict(pairs=len(rows), speedup=round(gcc/igcc, 5))
    for side, value in zip(SIDES, (gcc, igcc)):
        wall = [row[side]["wall_ms"] for row in rows]
        result[side] = {key: round(value, 4), "min_ms": min(wall), "max_ms": max(wall)}
    return result


def verify(doc):
    keys = """schema config jobs linker gcc_cache igcc_cache pch unity_allowed ctest igcc_overrides
              excluded_paths symlinks versions machine languages pairs summary"""
    require(set(doc) == set(keys.split()), "unexpected top-level fields")
    require(doc["machine"] in ("aarch64", "x86_64") and type(doc["jobs"]) is int
            and 1 <= doc["jobs"] <= 128, "invalid host or job count")
    require(doc["excluded_paths"] == doc["symlinks"] == 0, "file exclusions or symlinks")
    require(all(type(doc[k]) is bool for k in ("ctest", "gcc_cache", "igcc_cache", "unity_allowed",
                                                "igcc_overrides")), "invalid option type")
    v = doc["versions"]
    require(set(v) == VERSIONS and all(re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,3}(?:-[0-9]+)?", x)
                                       for x in v.values()), "unexpected version information")
    require({v[k] for k in ("gcc", "g++", "igcc", "ig++")} == {"14.2.0"}, "unexpected compiler")
    rows = doc["pairs"]
    rounds = {8: 1, 10: 2, 14: 4}.get(len(rows))
    require(rounds is not None, "unknown trial length")
    with redirect_stdout(StringIO()):
        trial.validate(doc, rounds)
    for (step, _, _), row in zip(trial.plan(rounds), rows, strict=True):
        require(set(row) == set("first gcc igcc same_commands comparable scenario changed_files kind speedup".split())
                and row["same_commands"] is row["comparable"] is True, "invalid pair")
        require(row["changed_files"] == CHANGED[step], "unexpected changed file count")
        for side in SIDES:
            item = row[side]
            fields = set("wall_ms cpu_ms max_child_rss_kib objects pch unity_units cache idle elf_checked elf_mold".split())
            if step == "clean":
                fields.add("configure_ms")
            require(set(item) == fields and set(item["cache"]) == set(CACHE), "unexpected build fields")
            for k in ("wall_ms", "cpu_ms", "configure_ms"):
                if k in item:
                    x = item[k]
                    require(type(x) in (float, int) and isfinite(x) and (x >= 0 if k == "cpu_ms" else x > 0),
                            "invalid time")
            counts = [item[k] for k in ("max_child_rss_kib", "objects", "pch", "unity_units",
                                         "elf_checked", "elf_mold")]+list(item["cache"].values())
            require(all(type(n) is int and n >= 0 for n in counts) and item["max_child_rss_kib"] > 0,
                    "invalid RSS or counter")
        require(row["speedup"] == round(row["gcc"]["wall_ms"]/row["igcc"]["wall_ms"], 5),
                "pair speedup inconsistent")
    fresh = [row for row in rows if row["scenario"] == "new"]
    summary = {"clean": expected(rows[:2], True), "new": expected(fresh)}
    summary["new"]["by_kind"] = {kind: expected([r for r in fresh if r["kind"] == kind])
                                  for kind in ("local", "spread", "private", "public")}
    require(doc["summary"] == summary, "pilot summary inconsistent")
    return rounds


def metrics(rows, clean=False):
    op = median if clean else sum
    wall = times(rows, "wall_ms", op)
    ratios = [r["gcc"]["wall_ms"]/r["igcc"]["wall_ms"] for r in rows]
    result = dict(pairs=len(rows), wall_ms=wall, cpu_ms=times(rows, "cpu_ms", op),
                  speedup=wall[0]/wall[1], saving_pct=100*(1-wall[1]/wall[0]),
                  paired_speedup_median=median(ratios), wins=sum(x > 1 for x in ratios))
    if clean:
        result["configure_ms"] = times(rows, "configure_ms", median)
        result["child_rss_mib"] = [k/1024 for k in times(rows, "max_child_rss_kib", median)]
    return result


def sensitivity(numbered):
    """Remove each pair in turn only as a sensitivity check. The score retains all rows."""
    def gain(row):
        return row["gcc"]["wall_ms"]-row["igcc"]["wall_ms"]

    num, largest = max(numbered, key=lambda pair: abs(gain(pair[1])))
    ratios = {i: metrics([r for j, r in numbered if j != i])["speedup"] for i, _ in numbered}
    total = sum(gain(r) for _, r in numbered)
    return dict(largest_abs_gap_pair=num, gap_ms=gain(largest), total_gap_ms=total,
                gap_fraction=gain(largest)/total if total else None,
                without_largest=ratios[num], leave_one_out=[min(ratios.values()), max(ratios.values())])


def analyze(raw):
    doc = json.loads(raw, object_pairs_hook=unique)
    rounds = verify(doc)
    rows = doc["pairs"]
    fresh = [(n, row) for n, row in enumerate(rows, 1) if row["scenario"] == "new"]
    edits = [r for _, r in fresh]
    result = dict(sha256=sha256(raw).hexdigest(), machine=doc["machine"], jobs=doc["jobs"], header_rounds=rounds,
                  clean=metrics(rows[:2], True), new=metrics(edits), first_four_edits=metrics(edits[:4]),
                  undo=metrics([rows[3]]), idle=metrics([rows[4]]), sensitivity=sensitivity(fresh))
    result["cache"] = {side: {k: sum(r[side]["cache"][k] for r in rows) for k in CACHE} for side in SIDES}
    result["by_kind"] = by_kind = {}
    for kind in ("local", "spread", "private", "public"):
        group = [(n, r) for n, r in fresh if r["kind"] == kind]
        by_kind[kind] = metrics([r for _, r in group])
        if len(group) > 1:
            by_kind[kind]["first"] = {s: metrics([r for _, r in group if r["first"] == s]) for s in SIDES}
            by_kind[kind]["sensitivity"] = sensitivity(group)
    return result


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="*", help="default: all qt-pilot040*.json files in release 0.4.0")
    parser.add_argument("--verify", action="store_true", help="print only SHA-256 after validation")
    opts = parser.parse_args()
    files = opts.files or sorted(RELEASE.glob("*/qt-pilot040*.json"))
    require(files, "no Qt pilot reports found")
    results = [analyze(path.read_bytes()) for path in files]
    if opts.verify:
        for path, summary in zip(files, results):
            print(summary["sha256"], path.parent.name+"/"+path.name)
    else:
        print(json.dumps(results, indent=2, allow_nan=False))


if __name__ == "__main__":
    try:
        main()
    except (KeyError, TypeError, ValueError, OverflowError, OSError) as error:
        print("qt_report:", error, file=sys.stderr)
        sys.exit(1)
