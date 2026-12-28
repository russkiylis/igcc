#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Prioritize guarded private-header work using the pinned Qt sources and previously measured task times."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
import re
import shlex

import qt_groups as qt
from qt_groups import plan, require, sha

HERE = Path(__file__).resolve().parent
RESULT = HERE/"qt-guards.json.gz"
IDENT = rb"([A-Za-z_][a-zA-Z_0-9]*)"
FILE = rb'(<[a-zA-Z_0-9.+/-]+>|"[a-zA-Z_0-9.+/-]+")'
GUARDED = re.compile(rb"("+plan.BANNER+rb")#ifndef "+IDENT+rb"\n#define \2\n("+plan.BANNER+rb")#include "+FILE+rb"\n")
LIMIT = 8192
KINDS = ("first", "layout", "extent")


def literal(token):
    return (re.fullmatch(FILE, token) and not any(k in token for k in (b"//", b"..", b"/*")))


def header_pair(path, source, header):
    """No claim about macro use below the cut. Match only two simple literal forms."""
    outer, inside = plan.OUTER.match(source), GUARDED.match(header)
    if not (outer and inside and outer.end() < min(LIMIT, len(source))
            and inside.end() < min(LIMIT, len(header))):
        return None
    if outer[2] != path.with_suffix(".h").name.encode():
        return None
    first, guard, second, include = inside.groups()
    if not literal(include):
        return None
    # Never replace guard substrings inside comments or inside a header name.
    layout = b"\0".join((outer[1], first, second, include))
    return [include.decode(), sha(layout), len(guard), outer.end(), inside.end()]


def extract(git, rows):
    files, source = qt.extract(git, rows)
    require(source == qt.SOURCE_SHA, "original Qt inputs")
    records = []
    for i,r in enumerate(rows):
        path = Path(r["file"])
        if path.suffix != ".cpp" or str(path) not in files:
            continue
        description = header_pair(path, files[str(path)], files.get(str(path.with_suffix(".h")), b""))
        if description:
            records.append([i, *description])
    return records


def options(row):
    source = row["file"]
    args = shlex.split(row["command"])
    if not (len(args) >= 5 and args[0] == "/usr/bin/g++" and args[-4:] == ["-o", row["output"], "-c", source]
            and Path(row["output"]).name == Path(source).name+".o"
            and plan.BASENAME.fullmatch(Path(source).name) and len(Path(source).name) <= 255):
        return None
    flags = args[1:-4]
    if any(a in qt.HARDENING and b in plan.OPERANDS for b,a in zip(flags,flags[1:])):
        return None
    try:
        if plan.flags([a for a in args if a not in qt.HARDENING], source) != tuple(a for a in flags if a not in qt.HARDENING):
            return None
    except ValueError:
        return None
    return (row["directory"], str(Path(source).parent), *args[:-4])


def group(rows, entries):
    indexes = [e[0] for e in entries]
    require(indexes == sorted(set(indexes)) and all(type(i) is int and 0 <= i < len(rows) for i in indexes),
            "command order")
    count = Counter(r["file"] for r in rows)
    groups = {k:defaultdict(list) for k in KINDS}
    for i, token, layout, length, outer, inner in entries:
        path = rows[i]["file"]
        require(qt.kind(path) == "source" and path.endswith(".cpp") and literal(token.encode())
                and all(type(v) is int for v in (length, outer, inner))
                and re.fullmatch("[a-f0-9]{64}", layout) and 0 < outer < LIMIT and 0 < 2*length < inner < LIMIT,
                "bad include pair")
        common = options(rows[i])
        if count[path] != 1 or not common:
            continue
        # Split candidates at each level. No two translation units may be
        # combined unless every original flag and the source directory match.
        groups["first"][common, token].append(i)
        groups["layout"][common, token, layout].append(i)
        groups["extent"][common, token, layout, length, outer, inner].append(i)
    return groups


def metrics(rows, times, groups, minimum):
    selected, remaining = [], []
    top = []
    for key, members in groups.items():
        if len(members) < minimum:
            continue
        sequence = sorted(members, key=lambda i:(times["igcc"][rows[i]["output"]][0],i))
        selected.extend(sequence)
        remaining.extend(sequence[2:])
        top.append((len(sequence), key[1], sequence[0]))
    return dict(groups=len(top), units=qt.cost(selected, rows, times), later=qt.cost(remaining, rows, times),
                largest=[list(item) for item in sorted(top, key=lambda k:(-k[0], k[1], k[2]))[:5]])


def build(rows, times, ids, entries):
    groups = group(rows, entries)
    stats = {f"{k}-{n}":metrics(rows, times, groups[k], n) for k in KINDS for n in (2,3,5)}
    return dict(format=1, source=qt.SOURCE_SHA, inputs=ids, pairs=entries, stats=stats,
                all=qt.cost(range(len(rows)), rows, times),
                rules={p.name:sha(p.read_bytes()) for p in (Path(__file__),Path(qt.__file__),Path(plan.__file__))})


def verify(git=None, write=False):
    rows, times, ids = qt.inputs()
    if git:
        entries = extract(git, rows)
    else:
        require(not write, "regeneration needs the seven pinned Git trees")
        entries = json.loads(gzip.decompress(RESULT.read_bytes()))["pairs"]
    report = build(rows, times, ids, entries)
    if write:
        RESULT.write_bytes(gzip.compress((json.dumps(report, sort_keys=True, separators=(",", ":"))+"\n").encode(),
                                         mtime=0))
    require(report == json.loads(gzip.decompress(RESULT.read_bytes())), "stale group report")
    print(len(entries), "direct guarded header pairs")
    base = report["all"]["ms"]["igcc"]
    for key, item in report["stats"].items():
        a, b = item["units"], item["later"]
        print(key, item["groups"], a["commands"], f"{100*a['ms']['igcc']/base:.2f}%",
              "after two", b["commands"], f"{100*b['ms']['igcc']/base:.2f}%")
    print(report["stats"]["layout-3"]["largest"])


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--git", type=Path)
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    verify(args.git, args.write)
