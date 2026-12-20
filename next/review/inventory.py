#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Replay the GCC 14 inventory method on pristine GNU 16.2.0 sources."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import gzip
import hashlib
import json
from pathlib import Path
import sys
import tarfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"review"))
from index import SUFFIXES, area, ast, store
from ledger import load

ARCHIVE = "e6738e29597f733270731aa90600f37ffdc045079dfc27ec7e8192cc81085c3e"
ROOTS = {"gcc", "include", "libcpp", "libiberty", "libcc1", "libdecnumber", "libbacktrace", "libgcc"}
EXCLUDE = ("gcc/testsuite/", "gcc/po/", "gcc/doc/", "gcc/ada/doc/")
HERE = Path(__file__).resolve().parent


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def inventory(archive, out):
    if digest(archive) != ARCHIVE:
        raise ValueError("expected the original gcc-16.2.0.tar.xz")
    out.mkdir(parents=True, exist_ok=False)
    files, definitions, groups = {}, [], defaultdict(Counter)
    with tarfile.open(archive, "r|xz") as tar:
        for m in tar:
            if not m.isfile():
                continue
            name = m.name.removeprefix("./").removeprefix("gcc-16.2.0/")
            if name.split("/")[0] not in ROOTS or name.startswith(EXCLUDE):
                continue
            if name in files:
                raise ValueError("duplicate "+name)
            data = tar.extractfile(m).read()
            files[name] = hashlib.sha256(data).hexdigest()
            row = groups[area(name)]
            row["files"] += 1
            if Path(name).suffix not in SUFFIXES:
                continue
            row["parsed"] += 1
            for item in ast(data, name):
                definitions.append(item)
                row["definitions"] += 1
                row["parse_flags"] += item[-2]
    store(out/"files.tsv.gz", sorted(files.items()))
    store(out/"definitions.tsv.gz", sorted(definitions))
    (out/"areas.json").write_text(json.dumps(groups, indent=2, sort_keys=True)+"\n")


def map_notes(out):
    notes, _, _ = load()
    bodies, symbols = defaultdict(list), defaultdict(list)
    with gzip.open(out/"definitions.tsv.gz", "rt") as f:
        for line in f:
            path, start, end, name, flag, sha = line.rstrip("\n").split("\t")
            row = (path, start, end, name, flag, sha)
            bodies[name, sha].append(row)
            symbols[path, name].append(row)
    for n in notes:
        exact = bodies[n.name, n.digest]
        here = [x for x in exact if x[0] == n.path]
        other = symbols[n.path, n.name]
        if len(here) == 1:
            tag, dest = "identical", here[0]
        elif len(exact) == 1:
            tag, dest = "moved-identical", exact[0]
        elif len(other) == 1 and not exact:
            tag, dest = "changed-candidate", other[0]
        else:
            tag = "ambiguous" if exact or other else "unmatched"
            dest = ("-",)*6
        yield (n.path, n.start, n.end, n.name, n.digest, n.stage, tag, *dest)


def verify_notes(out):
    lines = (HERE/"notes.tsv").read_text().splitlines()
    seen = set()
    for line in lines[1:]:
        path, start, end, name, flag, sha, stage, reason, action = line.split("\t")
        if (int(start) > int(end) or flag not in ("0", "1") or len(sha) != 64
                or stage not in ("read", "proposal", "prototype", "tested", "packaged")
                or not name or not reason or not action):
            raise ValueError("invalid review entry")
        row = "\t".join([path, start, end, name, flag, sha])
        if row in seen:
            raise ValueError("duplicate entry")
        seen.add(row)
    full = out/"definitions.tsv.gz"
    if full.is_file():
        pending = seen.copy()
        with gzip.open(full, "rt") as f:
            for row in f:
                pending.discard(row.rstrip("\n"))
        if pending:
            raise ValueError("unmatched definitions: "+str(pending))
    print(len(seen), "GNU 16.2 reviews")


def verify(results):
    report = json.loads((results/"summary.json").read_text())
    areas = json.loads((results/"areas.json").read_text())
    total = sum((Counter(x) for x in areas.values()), Counter())
    notes, _, _ = load()
    remaining = {(n.path, n.start, n.end, n.name, n.digest, n.stage) for n in notes}
    choices = Counter()
    if report["archive"] != ARCHIVE or total != report["inventory"]:
        raise ValueError("inventory differs")
    path = results/"transfer.tsv.gz"
    if report["transfer_sha256"] != digest(path):
        raise ValueError("transfer table differs")
    with gzip.open(path, "rt") as f:
        for row in f:
            old, start, end, name, sha, stage, tag, new, _, _, symbol, _, body = row.rstrip("\n").split("\t")
            remaining.remove((old, int(start), int(end), name, sha, stage))
            if tag.endswith("identical") and (name != symbol or body != sha or (old == new) != (tag == "identical")):
                raise ValueError("incorrect body match")
            if tag == "changed-candidate" and (name != symbol or old != new or sha == body):
                raise ValueError("incorrect candidate")
            choices[tag] += 1
    if remaining or choices != report["notes"]:
        raise ValueError("incomplete transfer")
    print(dict(total), dict(choices))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--archive", type=Path)
    p.add_argument("--out", type=Path, default=HERE)
    args = p.parse_args()
    if args.archive:
        inventory(args.archive, args.out)
        mapping = list(map_notes(args.out))
        store(args.out/"transfer.tsv.gz", mapping)
        areas = json.loads((args.out/"areas.json").read_text())
        report = dict(archive=ARCHIVE, inventory=sum((Counter(x) for x in areas.values()), Counter()),
                      notes=Counter(x[6] for x in mapping), transfer_sha256=digest(args.out/"transfer.tsv.gz"))
        (args.out/"summary.json").write_text(json.dumps(report, indent=2, sort_keys=True)+"\n")
    verify(args.out)
    verify_notes(args.out)
