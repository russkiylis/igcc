#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check normalized warning lines against the build logs and publish only counts."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from qt_build import check, compare, require, save, sha

OPTION = r"-W[a-zA-Z0-9_+=.-]+"


def measure(logs, path):
    report = json.loads(path.read_text())
    label = "real-"+report["package"]["driver"]
    require(sha(logs/(label+"-build.log")) == report["logs"]["-build.log"], "build log changed")
    totals, warnings = check.diagnostics(logs, label)
    digest = sha256(json.dumps(warnings, sort_keys=True).encode()).hexdigest()
    require(digest == report["warning_set"] and totals == report["diagnostics"], label)
    counts = Counter()
    for line, n in warnings.items():
        match = re.search(r"\[("+OPTION+r")\]", line)
        counts[match[1] if match else "unclassified"] += n
    return dict(summary=sha(path), unique_lines=len(warnings), counts=counts)


def verify(data, reports):
    require(set(data) == set(reports), "wrong compilers")
    digests = {}
    for compiler, path in reports.items():
        report = json.loads(path.read_text())
        result = data[compiler]
        entries = result["counts"]
        count = report["diagnostics"]["warnings"]
        require(report["package"]["driver"] == compiler and sha(path) == result["summary"]
                and type(result["unique_lines"]) is int and 0 <= result["unique_lines"] <= count
                and bool(result["unique_lines"]) == bool(count)
                and sum(entries.values()) == count
                and all((k == "unclassified" or re.fullmatch(OPTION, k)) and type(n) is int and n > 0
                        for k, n in entries.items()), compiler)
        digest = report["warning_set"]
        entry = entries, result["unique_lines"]
        require(digests.setdefault(digest, entry) == entry, "same digest with different counters")
        print(compiler, count, "lines,", result["unique_lines"], "distinct,", Counter(entries).most_common(3))
    a, b = (json.loads(reports[k].read_text())["warning_set"] for k in ("gcc", "igcc"))
    print("GNU normalized warning multiset", "identical" if a == b else "different")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--logs", type=Path, help="create a report from the original logs")
    a = p.parse_args()
    paths = {label: f for label in ("gcc", "igcc", "clang")
             if (f := a.folder/f"real-{label}-summary.json").exists()}
    compare(list(paths.values()))
    output = a.folder/"warnings.json"
    if a.logs:
        result = {k: measure(a.logs, v) for k, v in paths.items()}
        verify(result, paths)
        save(output, result)
    else:
        verify(json.loads(output.read_text()), paths)
