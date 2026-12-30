#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Count additional pairs, then check concurrency on the archived Ninja timeline."""
from argparse import ArgumentParser
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]/"headers"))
import coverage_qt as old
from coverage_qt import need, cost, kind

FILE = HERE/"results/pairs.json.gz"


def collect(git, rows, prior):
    seq = json.loads(old.old.RECORD.read_bytes())["categories"]
    with TemporaryDirectory() as name:
        root = Path(name).resolve()
        planner = old.staged_planner(root)
        folder, commands = old.stage(root, git, rows, seq)
        def project(n):
            return old.classify(rows, planner.select(commands, folder, {}, n, guards=True))
        need(project(3) == prior["profiles"]["guards"], "default planner changed")
        return project(2)


def timing(intervals):
    (a,b),(c,d) = sorted(intervals)
    need(0 <= a <= b and 0 <= c <= d, "invalid interval")
    common = max(0, min(b,d)-c)
    return common, max(0, c-b)


def compare(rows, times, prior, candidate):
    groups = candidate["groups"]
    labels = candidate["labels"]
    ref = prior["profiles"]["guards"]
    need(len(labels) == len(rows) and set(labels) <= set(old.CATEGORIES), "unknown label")
    need(groups == sorted(groups) and all(g == sorted(g) and len(g) >= 2 for g in groups), "group size")
    original = sorted(tuple(g) for g in ref["groups"])
    need(sorted(tuple(g) for g in groups if len(g)>2) == original, "existing groups changed")
    members = sorted(i for g in groups for i in g)
    need(members == [i for i,k in enumerate(labels) if k in "LNGQ"], "membership")
    need(all(len({labels[i] for i in g})==1 for g in groups), "mixed group")
    pairs = [g for g in groups if len(g)==2]
    delta = sorted(i for g in pairs for i in g)
    need(delta == [i for i,(a,b) in enumerate(zip(ref["labels"],labels,strict=True)) if a!=b]
         and all(ref["labels"][i] in "SX." for i in delta), "unexpected membership changes")
    need(all(kind(rows[i]["file"]) == ("qml-cache" if labels[i]=="Q" else "source")
             for i in delta), "wrong file category")
    total = cost(range(len(rows)),rows,times)["ms"]["igcc"]
    def section(indices):
        ms = cost(indices,rows,times)["ms"]["igcc"]
        return dict(count=len(indices), prior_task_ms=ms, share_percent=round(100*ms/total,3))
    def overlaps(pairs):
        overlap = [timing([times["igcc"][rows[i]["output"]] for i in group]) for group in pairs]
        return dict(groups=len(pairs), overlap=sum(x>0 for x,gap in overlap),
                    gap_at_least_second=sum(gap>=1000 for x,gap in overlap))
    return dict(total=section(members), groups=len(groups), added=section(delta),
                by_mode={k:overlaps([g for g in pairs if labels[g[0]]==k]) for k in "LNGQ"},
                pairs=overlaps(pairs))


def run(git=None, create=False):
    rows,times,ids = old.inputs()
    prior = json.loads(old.RECORD.read_bytes())
    need(prior["inputs"]==ids and prior["runtime"]==old.assemble.hashes(), "changed source or planner")
    if git:
        candidate = collect(git, rows, prior)
    else:
        candidate = json.loads(gzip.decompress(FILE.read_bytes()))["plan"]
    doc = dict(format=1, original=old.digest(old.RECORD), program=old.digest(Path(__file__)),
               plan=candidate, summary=compare(rows,times,prior,candidate))
    if create:
        need(git and not FILE.exists(), "new experiment needs the pinned Git inputs")
        with FILE.open("xb") as out:
            out.write(gzip.compress(json.dumps(doc,sort_keys=True,separators=(",",":")).encode(),mtime=0))
    raw = gzip.decompress(FILE.read_bytes())
    need(doc == json.loads(raw), "results changed")
    return doc["summary"], sha256(raw).hexdigest()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--git",type=Path)
    parser.add_argument("--create",action="store_true")
    args = parser.parse_args()
    print(*run(args.git,args.create))
