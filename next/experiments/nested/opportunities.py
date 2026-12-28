#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Static candidates for one extra level of includes. Never an acceptance test."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sys
import tarfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]/"review"))
from prefixes import ARCHIVE_SHA, PLAN_SHA, TREE, commands, require

BANNER = rb'(?:(?://[\x20-\x3e\x40-\x5b\x5d-\x7e]*)?\n)*'
LEAF = rb'[a-zA-Z_0-9][a-zA-Z_0-9.-]*'
OUTER = re.compile(rb'(' + BANNER + rb')#include "(' + LEAF + rb'\.h)"\n')
INNER = re.compile(BANNER + rb'#pragma once\n' + BANNER + rb'#include "(' + LEAF + rb')"\n')
BASE = re.compile(r'[a-zA-Z0-9_-][a-zA-Z0-9_.-]*\.cpp')


def inspect_file(path, contents, private):
    name = PurePosixPath(path)
    if not BASE.fullmatch(name.name) or len(name.name) > 255:
        return None
    first = OUTER.match(contents)
    if not first or first[2] != name.with_suffix(".h").name.encode() or first.end() >= len(contents):
        return None
    second = INNER.match(private)
    if not second or second.end() >= min(len(private), 8192):
        return None
    return first[1], second[0], first.end(), second[1]


def read(archive, paths):
    with archive.open("rb") as f:
        require(hashlib.file_digest(f, "sha256").hexdigest() == ARCHIVE_SHA, "archive checksum")
    wanted = {TREE+p for p, flags in paths} | {TREE+str(PurePosixPath(p).with_suffix(".h")) for p, _ in paths}
    result = {}
    with tarfile.open(archive, "r|gz") as t:
        for m in t:
            if m.name in wanted and m.isfile():
                name = m.name[len(TREE):]
                require(name not in result, "duplicate")
                result[name] = t.extractfile(m).read(8193)
    require({p for p, _ in paths} <= result.keys(), "missing source")
    return result


def find_groups(paths, read_file):
    groups = defaultdict(list)
    for p, args in paths:
        path = PurePosixPath(p)
        pair = inspect_file(p, read_file(p), read_file(str(path.with_suffix(".h"))))
        if pair is None:
            continue
        banner, prefix, end, shared = pair
        groups[str(path.parent), args, banner, prefix, shared.decode()].append((p, end))
    for rows in groups.values():
        rows.sort()
    return groups


def report(archive):
    totals, paths = commands()
    contents = read(archive, paths)
    groups = find_groups(paths, lambda f: contents.get(f, b""))
    counts = Counter(map(len, groups.values()))
    series = [{"size": k, "groups": counts[k]} for k in sorted(counts)]
    ranking = sorted(((len(v), k[0], k[4]) for k, v in groups.items()), reverse=True)
    return dict(format=1, archive=ARCHIVE_SHA, plan=PLAN_SHA, totals=totals, histogram=series,
                largest=[dict(size=s, directory=d, header=h) for s, d, h in ranking[:10]],
                matching=sum(s*number for s, number in counts.items()),
                after_first=sum((s-1)*number for s, number in counts.items()),
                after_two=sum(max(0, s-2)*number for s, number in counts.items()))


def verify(data):
    require(data["format"] == 1 and data["archive"] == ARCHIVE_SHA and data["plan"] == PLAN_SHA
            and data["totals"] == commands()[0], "identity")
    rows = data["histogram"]
    sizes = [r["size"] for r in rows]
    require(sizes == sorted(set(sizes)) and all(type(x) is int and x > 0 for r in rows
                                               for x in (r["size"], r["groups"])), "histogram")
    expected = sorted((s["size"] for s in rows for _ in range(s["groups"])), reverse=True)
    require([g["size"] for g in data["largest"]] == expected[:10], "largest")
    require(sum(expected) == data["matching"] <= data["totals"]["cpp_source"] and
            sum(n-1 for n in expected) == data["after_first"] and
            sum(max(0, n-2) for n in expected) == data["after_two"], "counts")
    print("candidate commands, after one match, after two:", data["matching"], data["after_first"],
          data["after_two"])


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("out", type=Path)
    cli.add_argument("--archive", type=Path)
    args = cli.parse_args()
    if args.archive:
        doc = report(args.archive)
        verify(doc)
        with args.out.open("x") as stream:
            json.dump(doc, stream, indent=2, sort_keys=True)
            stream.write("\n")
    else:
        verify(json.loads(args.out.read_bytes()))
