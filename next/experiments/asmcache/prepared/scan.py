#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare the complete selector with a literal-prefix scan of the same assembly bytes."""
from argparse import ArgumentParser
import json
from pathlib import Path
import re
import sys
from time import monotonic_ns as now
from types import SimpleNamespace

from prepare import canonical, digest, encode, private, r, read, require, s
from snapshot import PARTS, fields, sha

# Python's multiline ^ prevents the search from starting with the fixed literal.
# Search for candidates first, then enforce exactly the same line-start rule.
MARK = re.compile(rb"\.L(?:C|EH[BE])[0-9]+:")
LC = re.compile(rb"\.LC([0-9]+):[ \t]*$", re.M)
SWITCH = re.compile(rb"\.(?:section|text|data|bss|previous|subsection|pushsection|popsection)\b[^\n]*")


def line_start(data, m):
    return m.start() == 0 or data[m.start()-1] == 10


def previous(base, candidates):
    data = base.assembly
    proven, cursor, in_text = set(), 0, False
    for i in sorted(candidates):
        start = base.index[i][0]
        for tag in SWITCH.finditer(data, cursor, start):
            at = tag.start()
            begin = data.rfind(b"\n", 0, at)+1
            # A multiline ^ does not turn a mid-line lower bound into a newline.
            if begin >= cursor and not data[begin:at].strip(b" \t"):
                in_text = tag[0].strip() == b".text"
        if in_text:
            proven.add(i)
        cursor = start
    return proven


def accounting(rows, data):
    """Same full-output checks as varasm/run_settings.py, changing only the label scan."""
    trees = {r[3]: r[4] for r in rows if r[0] == 3}
    rtl = {r[4] for r in rows if r[0] == 4}
    split = sum(r[0] == 1 for r in rows)
    static = sum(r[0] == 2 for r in rows)
    reserved = set(trees.values()) | rtl
    marked = {trees[r[3]] for r in rows if r[0] == 8} | {r[4] for r in rows if r[0] == 13}
    emitted = [trees[r[3]] if r[0] in (9, 20) else r[4] for r in rows if r[0] in (9, 12, 20)]
    actual = [int(m[1]) for m in LC.finditer(data) if line_start(data, m)]
    require(not any(r[0] in (15, 16) for r in rows), "unexpected alias")
    require(emitted == actual and len(actual) == len(marked) and set(actual) == marked
            and marked <= reserved, "LC definition order, marking or reservation")
    return dict(reserved_total=len(reserved)+split+static, split=split, static=static,
                tree=len(trees), rtl=len(rtl), reserved_lc=len(reserved), marked_lc=len(marked),
                emitted_lc=len(actual), unused_lc=len(reserved-marked),
                first_unused=sorted(reserved-marked)[:12])


def select(rows, base):
    """Specialize previous/entry for a pre-edit A with no cutoff."""
    data = base.assembly
    counts = accounting(rows, data)
    numbers, keep = s.select(rows, len(base.index), 0)
    order = {k:i for i, k in enumerate((r[1:3] for r in rows if r[0] == 5), 1)}
    keep.update(order[r[1:3]] for r in rows if r[0] in s.trace.TREE and r[1:3] in order)
    for i, (a, b) in enumerate(base.index, 1):
        if any(line_start(data, mark) for mark in MARK.finditer(data, a, b)):
            keep.add(i)
    first = 0
    while first+1 in keep:
        first += 1
        keep.remove(first)
    require(keep and first < len(numbers), "empty selective interval")
    inherited = previous(base, s.text_after(base, first, keep, entry=True))
    return counts, numbers, keep, first, inherited


def reference(rows, base):
    counts = s.settings.accounting(rows, base.assembly)
    numbers, keep, first = s.policy("previous", rows, base, 0)
    inherited = s.previous_text(base, s.text_after(base, first, keep, entry=True))
    return counts, numbers, keep, first, inherited


def fixture(root, pin):
    private(root)
    private(root/"A")
    raw = read(root/"prepared.json", 1 << 20)
    require(sha(pin) and digest(raw) == pin, "wrong measurement")
    a = json.loads(raw)["baseline"]
    manifest = read(root/"A/manifest.json", 1 << 20)
    require(digest(manifest) == a["seal"] and read(root/"A/complete", 66) == a["seal"].encode()+b"\n",
            "wrong seal")
    meta = json.loads(manifest)
    blobs = tuple(read(root/"A"/n) for n in PARTS)
    require(meta["parts"] == fields(blobs) and meta["context"] == a["context"]
            and meta["source"] == s.settings.SOURCES["A"], "wrong snapshot")
    trace = read(root/"witness.bin", s.trace.LIMIT+1)
    plan = read(root/"selector.bin", 1 << 24)
    require(digest(trace) == a["witness"] and digest(plan) == a["plan"], "changed selector")
    base = SimpleNamespace(index=r.frames(blobs[0], len(blobs[1])), assembly=blobs[1])
    rows = s.trace.decode(trace)
    require(len(rows) == a["events"] and len(base.index) == a["frames"], "count")
    return base, rows, plan, a


def run(root, pin, repeats):
    base, rows, plan, a = fixture(root, pin)
    results = []
    for i in range(repeats):
        pair = {}
        for fn in ((reference, select) if i % 2 == 0 else (select, reference)):
            start = now()
            counts, numbers, keep, first, inherited = fn(rows, base)
            table = encode(numbers, keep, inherited)
            elapsed = now()-start
            require(table == plan and counts == a["counts"] and len(keep) == a["retained"]
                    and first == a["first"] and len(inherited) == a["inherited"], "different plan")
            pair["reference_ns" if fn is reference else "literal_ns"] = elapsed
        results.append(pair)
    return dict(frames=len(base.index), events=len(rows), assembly_bytes=len(base.assembly),
                plan_bytes=len(plan), rows=results)


if __name__ == "__main__":
    try:
        cli = ArgumentParser(description=__doc__)
        cli.add_argument("root", type=Path)
        cli.add_argument("--report-sha256", required=True)
        cli.add_argument("--repeats", type=int, choices=range(1, 11), default=2)
        a = cli.parse_args()
        print(canonical(run(a.root.absolute(), a.report_sha256, a.repeats)).decode(), end="")
    except Exception as exc:
        t, lines = exc.__traceback__, []
        while t:
            if Path(t.tb_frame.f_code.co_filename).stem == "scan":
                lines.append(t.tb_lineno)
            t = t.tb_next
        print("declined", type(exc).__name__, lines, file=sys.stderr)
        sys.exit(2)
