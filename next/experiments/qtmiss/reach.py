#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Test a hypothetical guarded Qt grouping. Never run database commands."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "angles"))
import qt_plans as qt
from qt_plans import c, digest, need

RESULT = HERE / "survey.json"
PROBE = HERE / "probe.py"
PART = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_-]*")


def extract(git, rows):
    seq = json.loads(c.old.RECORD.read_bytes())["categories"]
    with TemporaryDirectory() as name:
        root = Path(name).resolve()
        (root / "lib").mkdir()
        qt.lab.stage(root / "lib/igcc-lab", root / "bin")
        # c.stage reads regular blobs at the pinned commits, including _p.h.
        # Prohibit lazy fetches and all Git transports, even for partial clones.
        with patch.dict(os.environ, GIT_ALLOW_PROTOCOL="", GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0"):
            build, _ = c.stage(root, git, rows, seq)
        db = build / "compile_commands.json"
        before = digest(db)
        run = subprocess.run([sys.executable, "-IB", PROBE, root], cwd=root, capture_output=True,
                             timeout=240, env={"LC_ALL": "C", "IGCC_CACHE": "0", "IGCC_PIPE": "0"})
        need(run.returncode == 0 and not run.stderr, "staged planner or probe failed")
        need(before == digest(db) and list(build.iterdir()) == [db], "database or output changed")
        need(re.fullmatch(rb'[\d\s,\[\]{}:"]+', run.stdout.replace(b'"guarded"', b'""')
                          .replace(b'"direct"', b'""')), "unexpected probe data")
        return json.loads(run.stdout)


def layout(source, output):
    """Recover the shared source root and target only for mirrored subtrees."""
    parts = output.parent.parts
    if output.is_absolute() or output.name != source.name + ".o" or parts.count("CMakeFiles") != 1:
        return None
    n = parts.index("CMakeFiles") + 2
    if n > len(parts) or not parts[n-1].endswith(".dir"):
        return None
    sub = parts[n:]
    if not all(PART.fullmatch(component) for component in sub):
        return None
    root = source.parent
    for component in reversed(sub):
        if root.name != component:
            return None
        root = root.parent
    return root, parts[:n], sub


def checked(records, plans, rows):
    need(set(records) == {"guarded", "direct"}, "record kinds")
    seen = set()
    keys = {}
    unique = Counter(r["file"] for r in rows)
    view = c.old.view
    check = lru_cache(maxsize=2048)(view.planner.options)
    for kind, entries in records.items():
        classes = [{}, {}]
        previous = -1
        normalized = {}
        for i, a, b in entries:
            need(all(type(x) is int for x in (i, a, b)) and previous < i < len(rows)
                 and i not in seen, "overlapping or unordered records")
            previous = i
            seen.add(i)
            for table, ident in zip(classes, (a, b)):
                need(table.setdefault(ident, len(table)) == ident, "noncanonical class")
            if kind == "direct":
                need(normalized.setdefault(a, b) == b, "inconsistent normalization")
            row = rows[i]
            labels = [plans[f"both-{n}"]["labels"][i] for n in (3, 2)]
            need(labels[0] in ("GSX" if kind == "guarded" else "SX")
                 and labels[1] in "GLSX" and c.kind(row["file"]) == "source"
                 and unique[row["file"]] == 1, "invalid source candidate")
            # Keep every ordered option and the working directory. The archived
            # database has one original driver, translated as in --assume-igxx.
            converted, changed = view.assumed(row)
            need(changed and row["command"].startswith("/usr/bin/g++ "), "driver")
            common, _ = view.planner.decode(converted, Path(row["directory"]), check)
            folder, source, out, compiler, flags = common
            need("-g3" not in flags, "macro debug")
            keys[i] = (folder, compiler, flags), source, Path(out)
    return keys


def candidates(records, keys, labels, minimum, mode):
    buckets = defaultdict(list)
    names = defaultdict(set)
    guards = defaultdict(set)
    dirs = defaultdict(set)
    direct = mode in ("exact", "notices")
    for i, shape, other in records["direct" if direct else "guarded"]:
        flags, source, output = keys[i]
        if direct:
            if labels[i] in "SX":
                key = flags, source.parent, output.parent, shape if mode == "exact" else other
                buckets[key].append(i)
            continue
        if labels[i] not in ("G" if mode == "merge" else "GSX"):
            continue
        path = layout(source, output)
        if path is None or (mode == "siblings" and len(path[2]) != 1):
            continue
        root, target, sub = path
        key = flags, root, target, shape
        buckets[key].append(i)
        dirs[key].add(sub)
        names[key].add(source.stem)
        guards[key].add(other)
    return [g for k, g in buckets.items() if len(g) >= minimum and
            (direct or (len(dirs[k]) >= 2 and len(names[k]) == len(guards[k]) == len(g)))]


def replace(plan, proposed):
    """Keep every existing group intact or absorb it whole. Never steal a literal."""
    members = {i for g in proposed for i in g}
    need(len(members) == sum(map(len, proposed)), "duplicate candidate")
    owner = {i: j for j, group in enumerate(proposed) for i in group}
    keep = []
    for group in plan["groups"]:
        where = {owner.get(i) for i in group}
        need(len(where) == 1, "split existing group")
        if where == {None}:
            keep.append(group)
        else:
            need(all(plan["labels"][i] == "G" for i in group), "displacing other routes")
    return sorted(keep + proposed)


def summarize(records, plans, keys, rows, times, minimum):
    plan = plans[f"both-{minimum}"]
    labels = plan["labels"]
    result = {}
    for mode in ("control", "exact", "notices", "merge", "siblings", "mirrored"):
        trial = [] if mode == "control" else candidates(records, keys, labels, minimum, mode)
        full = replace(plan, trial)
        added = [i for g in trial for i in g if labels[i] in "SX"]
        stats = qt.occupancy(full, rows, times["igcc"])
        count = sum(map(len, full))
        need(count == plan["command"]["shared"] + len(added), "lost members")
        result[mode] = dict(groups=len(full), members=count, intervals=stats,
                            changed_groups=len(trial), changed_members=sum(map(len, trial)),
                            added=len(added), added_ms=c.cost(added, rows, times)["ms"]["igcc"])
    return result


def report(git=None):
    original = qt.report()
    need(original == json.loads(qt.RESULT.read_bytes()), "stale Qt plans")
    rows, times, ids = c.inputs()
    records = extract(git, rows) if git else json.loads(RESULT.read_bytes())["records"]
    keys = checked(records, original["plans"], rows)
    totals = {str(n): summarize(records, original["plans"], keys, rows, times, n) for n in (3, 2)}
    return dict(format=1, inputs=ids, plans=digest(qt.RESULT), source=original["source"],
                scripts={p.name: digest(p) for p in (Path(__file__), PROBE)}, records=records,
                summary=totals)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--git", type=Path)
    cli.add_argument("--record", action="store_true")
    args = cli.parse_args()
    need(not args.record or (args.git and not RESULT.exists()), "new output and local trees required")
    data = report(args.git)
    if args.record:
        with RESULT.open("x") as f:
            json.dump(data, f, sort_keys=True, separators=(",", ":"))
            f.write("\n")
    need(data == json.loads(RESULT.read_bytes()), "different survey")
    for n, scenarios in data["summary"].items():
        for mode, result in scenarios.items():
            print(n, mode, result["groups"], "groups,", result["members"], "members,",
                  result["intervals"]["reuses"], "reuses,", result["added_ms"], "added job ms")
