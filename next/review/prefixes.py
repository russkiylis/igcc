#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""How many Qt Creator commands could even share a literal leading header?"""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
import lzma
from pathlib import Path, PurePosixPath
import re
import shlex
import tarfile

HERE = Path(__file__).resolve().parent
PLAN = HERE.parents[1]/"releases/0.4.0/github/plans/ide-gcc/compile_commands.json.xz"
PLAN_SHA = "3160350442bbe60af3454a1420399b10c9a22ba3fab76e092d1f726f5a0807c4"
TREE = "qt-creator-16.0.1/"
ARCHIVE_SHA = "c359c91f2b4b641b1fb0271384f74734c8ef8438c38f4823ef5fbaa6a18aa9e3"
WORK = "/work/sources043/"
SOURCE = WORK + "ide/"
BUILD = WORK + "ide-gcc"
INCLUDE = re.compile(rb'#[ \t]*include[ \t]*(<[^>\r\n]+>|"[^"\r\n]+")[ \t]*(?://.*)?')


def require(test, message):
    if not test:
        raise ValueError(message)


def headers(blob):
    """Conservative physical-line scan for this archive, never an eligibility check."""
    offset = 0
    comment = False
    for raw in blob.split(b"\n")[:-1]:
        offset += len(raw) + 1
        line = raw.strip(b" \t\r")
        if line.endswith((b"\\", b"??/")):
            return
        if comment:
            if b"*/" not in line:
                continue
            comment = False
            line = line.split(b"*/", 1)[1].lstrip()
        if not line or line.startswith(b"//"):
            continue
        if line.startswith(b"/*"):
            if b"*/" not in line[2:]:
                comment = True
                continue
            line = line[2:].split(b"*/", 1)[1].lstrip()
            if not line:
                continue
        hit = INCLUDE.fullmatch(line)
        if not hit:
            return
        yield hit[1], offset


def commands():
    raw = lzma.decompress(PLAN.read_bytes())
    require(sha256(raw).hexdigest() == PLAN_SHA, "unrecognized compilation database")
    entries = json.loads(raw)
    paths = []
    generated = c = 0
    for row in entries:
        path = row["file"]
        args = shlex.split(row["command"])
        require(row["directory"] == BUILD and args[-4:] == ["-o", row["output"], "-c", path],
                "unexpected compilation database row")
        if args[0] == "/usr/bin/gcc":
            c += 1
        elif args[0] == "/usr/bin/g++":
            require(not any(arg.endswith(".gch") or "cmake_pch" in arg for arg in args), "PCH")
            if path.startswith(BUILD + "/"):
                generated += 1
            else:
                require(path.startswith(SOURCE), "external file")
                paths.append((path[len(SOURCE):], tuple(args[:-4])))
        else:
            raise ValueError("unknown compiler")
    return dict(commands=len(entries), c=c, generated=generated, cpp_source=len(paths)), paths


def group_counts(rows, n):
    by_spelling, by_command, by_bytes = Counter(), Counter(), Counter()
    for name, args, lines, data in rows:
        if len(lines) < n:
            continue
        includes = tuple(spelling for spelling, end in lines[:n])
        by_spelling[includes] += 1
        by_command[args, includes] += 1
        by_bytes[args, PurePosixPath(name).parent, data[:lines[n-1][1]]] += 1

    def shared(counts):
        groups = [v for v in counts.values() if v > 1]
        return dict(groups=len(groups), members=sum(groups), followers=sum(groups)-len(groups),
                    maximum=max(groups, default=0))

    return dict(includes=n, eligible=by_spelling.total(), spelling=shared(by_spelling),
                command=shared(by_command), literal=shared(by_bytes))


def count(archive):
    with archive.open("rb") as f:
        import hashlib
        require(hashlib.file_digest(f, "sha256").hexdigest() == ARCHIVE_SHA, "unrecognized archive")
    totals, paths = commands()
    needed = {TREE + name for name, _ in paths}
    sources = {}
    with tarfile.open(archive, "r|gz") as tar:
        for item in tar:
            if item.name in needed:
                require(item.isfile() and item.name not in sources, "bad source")
                sources[item.name] = tar.extractfile(item).read()
    require(set(sources) == needed, ("missing sources", sorted(needed - set(sources))[:8]))
    rows = [(name, flags, list(headers(sources[TREE+name])), sources[TREE+name]) for name, flags in paths]
    return dict(archive=ARCHIVE_SHA, database=PLAN_SHA, totals=totals, unique_files=len(sources),
                flags=len({args for name, args in paths}),
                groups=[group_counts(rows, n) for n in (1, 2, 3, 4, 8)])


def verify(doc):
    totals, paths = commands()
    require(doc["archive"] == ARCHIVE_SHA and doc["database"] == PLAN_SHA, "input identity")
    require(doc["totals"] == totals and doc["flags"] == len({f for p, f in paths})
            and doc["unique_files"] == len({p for p, f in paths}), "commands")
    require([g["includes"] for g in doc["groups"]] == [1, 2, 3, 4, 8], "depth")
    previous = dict(eligible=len(paths), spelling=len(paths), command=len(paths), literal=len(paths))
    for group in doc["groups"]:
        limit = group["eligible"]
        require(0 <= limit <= previous["eligible"], "non-monotone input")
        previous["eligible"] = limit
        for kind in ("spelling", "command", "literal"):
            data = group[kind]
            n, members, follow, largest = (data[k] for k in ("groups", "members", "followers", "maximum"))
            require(0 <= 2*n <= members <= group["eligible"] and follow == members-n
                    and (n == members == largest == 0 or (2 <= largest <= follow+1 and members <= n*largest))
                    and follow <= min(previous[kind], limit), (kind, group))
            previous[kind] = limit = follow
    print(totals, "literal followers:", [g["literal"]["followers"] for g in doc["groups"]])


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    if args.archive:
        answer = count(args.archive)
        verify(answer)
        with args.report.open("x") as target:
            target.write(json.dumps(answer, sort_keys=True, indent=2) + "\n")
    else:
        verify(json.loads(args.report.read_text()))
