#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""What kept a backend function active? Classify the verified A without invoking GCC."""
from argparse import ArgumentParser
from bisect import bisect_right
from collections import defaultdict
from pathlib import Path
import re
import sys

import scan
from prepare import canonical, encode, require, s

EH = re.compile(rb"\.LEH([BE])([0-9]+):[ \t]*$", re.M)


def labels(base):
    """Only well-paired labels in a single frame can describe a DWARF call site."""
    starts = [a for a, _ in base.index]
    sites = defaultdict(int)
    bad, count, number, owner, opening = 0, 0, 0, 0, True
    for mark in EH.finditer(base.assembly):
        if not scan.line_start(base.assembly, mark):
            continue
        i = bisect_right(starts, mark.start())
        count += 1
        if opening:
            owner = i
        if (not i or base.index[i-1][1] < mark.end() or i != owner
                or mark[1] != (b"B" if opening else b"E") or mark[2] != str(number).encode()):
            bad += 1
        if not opening:
            sites[i] += 1
            number += 1
        opening = not opening
    return sites, count, bad+int(not opening)


def groups(base, rows, *, require_emitted=False):
    numbers, rtl = s.select(rows, len(base.index), 0)
    order = {k:i for i, k in enumerate((r[1:3] for r in rows if r[0] == 5), 1)}
    direct, reads, effects, seen = set(), set(), set(), set()
    for t, fn, uid, decl, _, detail in rows:
        i = order.get((fn, uid))
        if (t in (9, 20) if require_emitted else t == 8):
            seen.add(decl)
        if not i or t not in s.trace.TREE:
            continue
        if t == 7 and detail == 1 and decl in seen:
            reads.add(i)
        else:
            effects.add(i)
    for i, (a, b) in enumerate(base.index, 1):
        if any(scan.line_start(base.assembly, mark) for mark in scan.LC.finditer(base.assembly, a, b)):
            direct.add(i)
    sites, count, bad = labels(base)
    contributors = effects | direct | rtl
    only_read = reads - contributors
    return numbers, contributors, only_read, sites, count, bad


def reduce(base, rows, first, keep, *, fast_scan):
    """Drop only hits after actual emission. Still run all functions defining EH labels."""
    _, effects, hits, sites, _, bad = groups(base, rows, require_emitted=True)
    required = effects | set(sites)
    full = set(range(1, first+1)) | keep
    require(not bad and full == required | hits, "cannot classify all side effects")
    removed = hits - required
    require(removed, "no read-only frames")
    start = 0
    while start+1 in required:
        start += 1
        required.remove(start)
    require(required, "empty retained suffix")
    candidates = s.text_after(base, start, required, entry=True)
    inherited = (scan.previous if fast_scan else s.previous_text)(base, candidates)
    return start, required, inherited, len(removed)


def classify(base, rows, keep, through):
    _, constants, hits, sites, count, bad = groups(base, rows)
    eh = set(sites)
    after = set(range(through+1, len(base.index)+1))
    active = keep & after
    common = (constants | hits) & eh & after
    def summary(values):
        frames = values & after
        size = sum(base.index[i-1][1]-base.index[i-1][0] for i in frames)
        return dict(count=len(frames), bytes=size, sites=sum(sites.get(i, 0) for i in frames))
    return dict(frames=len(base.index), through=through, labels=count, label_errors=bad,
                unaccounted=len(active ^ ((constants | hits | eh) & after)), active=summary(active),
                constants=summary(constants), reads=summary(hits-eh),
                reads_eh=summary(hits & eh), eh=summary(eh), eh_constants=summary(constants & eh),
                eh_only=summary(eh-constants-hits), eh_tail=summary({i for i in eh if i > max(common, default=0)}))


def study(root, pin, through):
    base, rows, plan, a = scan.fixture(root, pin)
    counts, numbers, keep, first, inherited = scan.select(rows, base)
    require(encode(numbers, keep, inherited) == plan and counts == a["counts"]
            and first <= through < len(base.index), "different selector")
    return classify(base, rows, keep, through)


if __name__ == "__main__":
    try:
        cli = ArgumentParser(description=__doc__)
        cli.add_argument("root", type=Path)
        cli.add_argument("--report-sha256", required=True)
        cli.add_argument("--through", type=int, required=True)
        a = cli.parse_args()
        print(canonical(study(a.root.absolute(), a.report_sha256, a.through)).decode(), end="")
    except Exception as exc:
        print("declined", type(exc).__name__, file=sys.stderr)
        sys.exit(2)
