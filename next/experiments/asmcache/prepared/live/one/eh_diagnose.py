#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Inspect an existing A after an EH refusal. No compilation and no report-derived paths."""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
import re
import sys
from types import SimpleNamespace

from combined import p, canonical, digest, private, r, read, require
import counter
import impact
import scan
from snapshot import PARTS, fields, sha, receipt_ok

REFERENCE = re.compile(rb"\bDW\.ref\.[A-Za-z0-9_$@.]+")
SECTIONS = re.compile(rb"\.(?:section|text|data|bss|previous|subsection|pushsection|popsection)\b[^\n]*")


def fixture(root, pin):
    private(root)
    a = root/"A"
    private(a)
    raw = read(root/"baseline.json", 1 << 20)
    require(sha(pin) and digest(raw) == pin, "wrong baseline receipt")
    report = json.loads(raw)
    manifest = read(a/"manifest.json", 65536)
    meta = json.loads(manifest)
    require(canonical(report) == raw and canonical(meta) == manifest
            and digest(manifest) == report["seal"] and meta["source"] == p.s.settings.SOURCES["A"]
            and meta["context"] == report["context"] and meta["slot"] == "A"
            and read(a/"complete", 66) == report["seal"].encode()+b"\n", "invalid snapshot")
    blobs = tuple(read(a/n) for n in PARTS)
    require(meta["parts"] == fields(blobs), "wrong contents")
    receipt_ok(meta["receipt"], blobs[1])
    witness = read(root/"witness.bin", p.s.trace.LIMIT+1)
    plan = read(root/"selector.bin", p.PLAN_LIMIT)
    positions = read(root/"counter.bin", p.PLAN_LIMIT)
    require(digest(witness) == report["witness"] and digest(plan) == report["plan"]
            and digest(positions) == report["counter_receipt"], "wrong proof")
    base = SimpleNamespace(index=r.frames(blobs[0], len(blobs[1])), assembly=blobs[1])
    rows = p.s.trace.decode(witness)
    numbers, effects, hits, sites, labels, bad = impact.groups(base, rows, require_emitted=True)
    require(not bad and labels == 2*sum(sites.values()) and len(rows) == report["events"]
            and len(base.index) == report["frames"], "bad labels")
    first = report["first"]
    # Recognize both the rejected historical table and the stricter table.
    # This is a diagnostic only. The publisher always uses counter.derive.
    for forced in (counter.indirect_origins(base, sites), set()):
        keep = (effects if "omitted_reads" in report else effects | hits) | forced
        keep -= set(range(1, first+1))
        order = p.s.text_after(base, first, keep, entry=True)
        inherited = scan.previous(base, order)
        if counter.table(p.encode(numbers, keep, inherited), positions, sites) == plan:
            return base, keep, set(sites), hits, inherited
    raise ValueError("plan cannot be reconstructed")


def classify(base, keep, eh, hits, inherited, through, frame):
    text, index = base.assembly, base.index
    require(0 < through < len(index) and 0 <= frame <= len(index), "wrong ordinal")
    refs, emitted = set(), set()
    omitted = {i for i in eh-keep if i > through}
    require(omitted, "no skipped exception frames")
    counts = Counter(omitted=len(omitted), read_only=len(omitted & hits))
    focus = {}
    for i, (a, b) in enumerate(index, 1):
        c = index[i][0] if i < len(index) else len(text)
        names = {x[0] for x in REFERENCE.finditer(text, a, b)}
        if i not in omitted:
            emitted.update(names)
        else:
            refs.update(names)
            counts["with_ref"] += bool(names)
            counts["with_gap"] += c > b
            counts["before_active"] += i+1 in keep
            counts["before_text"] += i in inherited
            counts["except_table"] += text.find(b".gcc_except_table", a, b) != -1
            counts["contains_weak"] += text.find(b"\t.weak\t", a, b) != -1
            counts["contains_quad"] += text.find(b"\t.quad\t", a, b) != -1
        if frame and frame-2 <= i <= frame+1:
            directives = [m[0].strip() for m in SECTIONS.finditer(text, a, b)
                          if text[text.rfind(b"\n", a, m.start())+1:m.start()].strip() == b""]
            focus[i] = [int(i in keep), int(i in eh), int(i in hits), int(i-1 in inherited),
                        b-a, c-b, len(directives), int(bool(directives) and directives[-1] == b".text"),
                        len(names)]
    counts["ref_total"] = len(refs)
    counts["ref_only_skipped"] = len(refs-emitted)
    counts["tail_bytes"] = len(text)-index[-1][1]
    return dict(through=through, frames=len(index), counts=dict(counts), focus=focus)


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("--sha256", required=True)
    cli.add_argument("--through", type=int, required=True)
    cli.add_argument("--frame", type=int, default=0)
    args = cli.parse_args()
    data = classify(*fixture(args.root.absolute(), args.sha256), args.through, args.frame)
    print(canonical(data).decode(), end="")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("declined", type(exc).__name__, file=sys.stderr)
        sys.exit(2)
