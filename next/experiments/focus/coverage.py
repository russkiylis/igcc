#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Count single-file candidates in the archived Qt plan without executing any build command."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

import focus
from focus import HERE, routes, need
sys.path.insert(0, str(HERE.parents[1]/"review"))
import qt_groups as qt

REPORT = HERE/"coverage.json"


def commands(rows):
    counts = Counter(r["file"] for r in rows)
    eligible = {}
    for i, row in enumerate(rows):
        filename = row["file"]
        if not filename.endswith(".cpp") or qt.kind(filename) != "source" or counts[filename] != 1:
            continue
        # Keep every token after the executable, including the three hardening flags.
        args = routes.split_command(row["command"])
        need(args[0] == "/usr/bin/g++", "unexpected compiler")
        trial = dict(row)
        del trial["command"]
        trial["arguments"] = ["/usr/bin/ig++", *args[1:]]
        try:
            task = focus.command(trial, Path(row["directory"]), Path(filename))
        except ValueError:
            continue
        need(task.flags == tuple(args[1:-4]), "flag drift")
        eligible[i] = task
    return eligible


def select(git, rows, possible):
    data, key = qt.extract(git, rows)
    need(key == qt.SOURCE_SHA, "unexpected Qt source set")
    found = []
    for i, state in possible.items():
        buf = data.get(str(state.path), b"")
        try:
            cut = focus.boundary(buf)
        except ValueError:
            continue
        count = sum(bool(focus.INCLUDE.fullmatch(line)) for line in buf[:cut].splitlines(keepends=True))
        found.append([i, cut, count, sha256(buf[:cut]).hexdigest()[:16]])
    return found


def stats(rows, times, ids, found, possible):
    cpp = [i for i, r in enumerate(rows) if qt.kind(r["file"]) == "source" and r["file"].endswith(".cpp")]
    need(len(cpp) == 4351, "number of regular C++ files")
    selected = [i for i, _, _, _ in found]
    need(selected == sorted(set(selected)) and set(selected) <= set(possible) <= set(cpp), "wrong candidate IDs")
    need(all(0 < count <= cut < 8193 and len(h) == 16 and not set(h)-set("0123456789abcdef")
             for _, cut, count, h in found), "invalid source summary")
    groups = json.loads(qt.REPORT.read_text())["blocks"]["hardened"]
    siblings = {i for group in groups if len(group) >= 3 for i in group}
    sections = dict(all=range(len(rows)), cpp=cpp, possible=possible, eligible=selected,
                    multiple=[i for i, _, count, _ in found if count > 1],
                    without_group=sorted(set(selected)-siblings))
    return dict(format=1, inputs=ids, source=qt.SOURCE_SHA, prefix_limit=8193, minimum_group=3,
                candidates=found, statistics={k: qt.cost(v, rows, times) for k, v in sections.items()},
                policy={p.name:qt.sha(p.read_bytes()) for p in (Path(focus.__file__), Path(routes.__file__),
                        Path(focus.plan.__file__), Path(__file__))})


def verify(git=None, write=False):
    rows, times, ids = qt.inputs()
    possible = commands(rows)
    if git:
        entries = select(git, rows, possible)
    else:
        need(not write, "a fresh survey needs the seven pinned Qt trees")
        entries = json.loads(REPORT.read_text())["candidates"]
    doc = stats(rows, times, ids, entries, possible)
    if write:
        REPORT.write_text(json.dumps(doc, sort_keys=True, separators=(",", ":"))+"\n")
    need(doc == json.loads(REPORT.read_text()), "changed coverage data")
    counts = doc["statistics"]
    for name, row in counts.items():
        print(name, row["commands"], f'{100*row["ms"]["igcc"]/counts["all"]["ms"]["igcc"]:.2f}% of summed compile intervals')


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--git", type=Path)
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    verify(args.git, args.write)
