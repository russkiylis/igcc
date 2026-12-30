#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read one bounded numeric trace and optionally locate differences in another."""
from argparse import ArgumentParser
from collections import Counter
import json
import os
from pathlib import Path
import stat
from struct import Struct

ROW = Struct("<6I")
CAP = 262144
LIMIT = (CAP + 2) * ROW.size
HEAD = (0x31524156, 1, ROW.size, CAP, 0, 0)
END = 0x444E4556
NA = (1 << 32) - 1
EVENTS = ("", "split", "static", "tree_new", "rtl_new", "asm_begin", "asm_end",
          "tree_request", "tree_write", "tree_direct", "init", "rtl_hit",
          "rtl_emit", "rtl_mark", "tree_mark", "alias_emit", "alias_select",
          "shared_begin", "shared_end", "section", "tree_block")
ALLOC = {1, 2, 3, 4}
RTL = {4, 11, 12, 13, 15, 16}
TREE = {3, 7, 8, 9, 14, 20}
FILTERS = {"event": range(1, len(EVENTS)), "reserve": ALLOC, "mark": {8, 13, 14, 16},
           "emit": {9, 12, 15, 20}, "switch": {19}}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def checksum(rows):
    # A rolling integrity check for accidental damage, over six numeric words.
    result = 2166136261
    for row in rows:
        for value in row:
            result = ((result ^ value) * 16777619) & NA
    return result


def decode(data):
    require(2 * ROW.size <= len(data) <= LIMIT and len(data) % ROW.size == 0, "trace length")
    header, *rows, footer = ROW.iter_unpack(data)
    require(header == HEAD, "trace header")
    require(footer[4] == 0, "event cap exceeded")
    require(footer == (END, len(rows), footer[2], checksum(rows), 0, 0), "damaged or incomplete trace")
    labels = 0
    rtl, marked, trees, written, emitted, aliases = {}, set(), set(), set(), set(), {}
    for tag, _, _, uid, key, detail in rows:
        require(0 < tag < len(EVENTS), "unknown event")
        if tag in ALLOC:
            require(key == labels, "nonconsecutive allocation")
            labels += 1
        if tag in (5, 6, 10, 17, 18):
            require(key == labels and detail == 0, "counter at boundary")
        if tag == 3:
            require(uid != NA and uid not in trees, "tree allocation UID")
            trees.add(uid)
        if tag in (8, 9, 14, 20):
            require(uid in trees, "unknown tree UID")
        if tag == 8:
            require(uid not in written, "tree marked written twice")
            written.add(uid)
        if tag in (9, 20):
            require(uid in written and uid not in emitted, "tree output order")
            emitted.add(uid)
        if tag == 4:
            require(detail in (0, 1), "unknown RTL pool")
            rtl[key] = detail
        if tag in RTL:
            require(key in rtl, "unknown RTL number")
        if tag == 11:
            require(detail == rtl[key], "different RTL pool")
        if tag == 13:
            require(key not in marked and detail == 1, "duplicate or invalid RTL mark")
            marked.add(key)
        if tag in (12, 15, 16):
            require(key in marked, "unmarked RTL output")
        if tag == 16:
            require(key != detail and detail in marked and key not in aliases, "alias source")
            aliases[key] = detail
        if tag == 15:
            require(aliases.get(key) == detail, "alias output")
        if tag == 19:
            require(key <= 3, "section class")
    require(footer[2] == labels, "label count")
    require([r[0] for r in rows if r[0] in (17, 18)] == [17, 18], "missing shared pool phase")
    return rows


def load(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_size <= LIMIT, "trace file")
        data = stream.read(LIMIT + 1)
        require(len(data) == info.st_size, "trace size changed")
    return decode(data)


def summary(rows):
    counts = Counter(EVENTS[r[0]] for r in rows)
    return {"events": len(rows), "bytes": (len(rows) + 2) * ROW.size,
            "labels": sum(counts[EVENTS[t]] for t in ALLOC), "counts": dict(counts)}


def describe(item):
    if item is None:
        return None
    pos, row = item
    return [pos, EVENTS[row[0]], *(None if v == NA else v for v in row[1:4]), *row[4:]]


def compare(left, right):
    result = {}
    for name, tags in FILTERS.items():
        a, b = (iter((i, r) for i, r in enumerate(seq, 1) if r[0] in tags)
                for seq in (left, right))
        while True:
            x, y = next(a, None), next(b, None)
            if x is None or y is None or x[1] != y[1]:
                result[name] = None if x == y else [describe(x), describe(y)]
                break
    return result


def history(rows, label):
    alloc = next((r for r in rows if r[0] in ALLOC and r[4] == label), None)
    require(alloc is not None, "no such label")
    return [describe((i, r)) for i, r in enumerate(rows, 1)
            if (r == alloc or (alloc[0] == 3 and r[0] in TREE and r[3] == alloc[3])
                or (alloc[0] == 4 and r[0] in RTL and
                    (r[4] == label or (r[0] in (15, 16) and r[5] == label))))]


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--compare", type=Path)
    parser.add_argument("--label", type=int)
    args = parser.parse_args()
    try:
        trace = load(args.trace)
        report = summary(trace)
        if args.compare:
            other = load(args.compare)
            report["other"] = summary(other)
            report["first_difference"] = compare(trace, other)
        if args.label is not None:
            events = history(trace, args.label)
            report["label_events"] = len(events)
            report["first_16"] = events[:16]
        print(json.dumps(report, sort_keys=True, separators=(",", ":")))
    except (ValueError, OSError) as err:
        parser.exit(1, f"rejected: {err.strerror if isinstance(err, OSError) else err}\n")
