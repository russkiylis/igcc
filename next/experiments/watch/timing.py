#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Time new edits before the differential error and invalidation corpus."""
from argparse import ArgumentParser
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from branch import Branch, HERE, REFERENCE, compiler, digest, require
from source_edits import EDITS, identity, sequence
sys.path.insert(0, str(HERE.parent/"nested"))
from trial import group, prefixes, unpack
from creator import product


def trial(job, parent, tool, order):
    path = job.source
    src = path.read_bytes()
    split, changes = sequence(src, path.name)
    data = dict(order=order, **identity(path), rows=[])
    for i, (edit, version) in enumerate(changes.items()):
        job.write(version)
        row = dict(source=digest(version), change=edit, order=order if not i % 2 else order[::-1])
        samples = {}
        for side in row["order"]:
            if side == "edit":
                if not parent.active:
                    data["promotion"] = parent.promote(path, split)
                    require(data["promotion"]["status"] == 0, data["promotion"])
                samples[side] = parent.edit(path)
            else:
                samples[side] = job.direct(tool)
            row[side] = product(samples[side], job)
        samples["control"].check(samples["edit"])
        data["rows"].append(row)
    data["leave_ns"] = parent.leave()
    # Revisit a sibling after a body session. This is outside the edit timer.
    shared = parent.sibling(path)
    samples["control"].check(shared)
    data["again"] = product(shared, job)
    release = job.direct(REFERENCE)
    release.check(shared)
    data["released"] = product(release, job)
    job.write(src)
    return data


def study(folder, archive, tool):
    unpack(folder, archive)
    jobs, meta = group(folder, "sdk", 17)
    jobs = {j.source.name: j for j in jobs}
    first = jobs["addcmakeoperation.cpp"]
    data = dict(format=1, compiler=compiler(tool), reference=compiler(REFERENCE),
                jobs=1, archive=prefixes.ARCHIVE_SHA, options=meta["options"], files={},
                scripts={k: digest((HERE/k).read_bytes()) for k in ("timing.py", "branch.py", "source_edits.py")})
    with Branch(first, tool) as parent:
        data["root"] = dict(ns=parent.setup_ns, rss_kib=parent.rss_kib, tokens=parent.tokens,
                            search=parent.observe())
        initial = parent.sibling(first.source)
        first.direct(REFERENCE).check(initial)
        data["initial"] = product(initial, first)
        print("shared", data["root"], flush=True)
        for i, filename in enumerate(EDITS):
            order = ["control", "edit"] if not i % 2 else ["edit", "control"]
            data["files"][filename] = sample = trial(jobs[filename], parent, tool, order)
            show(filename, sample)
        result = parent.sibling(first.source)
        initial.check(result)
        data["final"] = product(result, first)
        require(data["root"]["search"] == parent.observe(), "parent mutated")
    totals(data)
    return data


def times(sample):
    a, b = (sum(r[k]["ns"] for r in sample["rows"]) for k in ("control", "edit"))
    return a, b, b+sample["promotion"]["ns"]+sample["leave_ns"]


def show(name, sample):
    a, b, c = times(sample)
    print(f"{name} {a/1e9:.3f} -> {b/1e9:.3f} + setup {(c-b)/1e9:.3f} s, {a/c:.3f}x", flush=True)


def totals(doc):
    a, b, c = map(sum, zip(*(times(v) for v in doc["files"].values())))
    d = c+doc["root"]["ns"]
    print(f"16 edits {a/1e9:.3f} -> {b/1e9:.3f}, with transitions {c/1e9:.3f}, "
          f"including initial shared parse {d/1e9:.3f} s ({a/d:.3f}x)", flush=True)
    return a, b, c, d


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("tool", type=Path)
    cli.add_argument("archive", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    require(not args.output.exists(), "output file exists")
    with TemporaryDirectory() as tmp:
        doc = study(Path(tmp).resolve(), args.archive.absolute(), args.tool.absolute())
    with args.output.open("x") as f:
        json.dump(doc, f, sort_keys=True, indent=2)
        f.write("\n")
