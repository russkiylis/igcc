#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Map the archived Qt compile plan to measured Ninja intervals and regular sources at pinned commits."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
import lzma
from pathlib import Path
import re
import shlex
import subprocess
import sys
from tempfile import TemporaryFile

from prefixes import HERE, WORK, headers, require
sys.path.insert(0, str(HERE.parent/"lab"))
import plan

REPO = HERE.parents[1]
COMMANDS = REPO/"releases/0.4.0/github/plans/real-gcc/compile_commands.json.xz"
INTERVALS = HERE.parent/"results/qt6/ryzen/intervals.json.gz"
MANIFEST = REPO/"bench/github/sources.json"
REPORT = HERE/"qt-groups.json"
SRC, OUT = WORK+"src/", WORK+"real-gcc/"
HARDENING = {"-fstack-clash-protection", "-fcf-protection=full", "-ftrivial-auto-var-init=pattern"}
SOURCE_SHA = "5ac2ed703fa90bdddc3a50c7a188d529037ac6f1115059806d9fd69a653face6"
BUCKETS = ("source", "mocs", "moc", "resources", "qml-loader", "qml-cache", "qml-types", "other")
MODES = ("lab", "hardened", "quote", "angle", "qml-plan")


def sha(data):
    return sha256(data).hexdigest()


def inputs():
    raw = lzma.decompress(COMMANDS.read_bytes())
    clock = gzip.decompress(INTERVALS.read_bytes())
    require(sha(raw) == "c29403691d3d92409387f800995df4d512f7eb05d222579e5a73e757e30d5c02"
            and sha(clock) == "234c132332ccd0c26e35c931cc1959aaef794fb3b115b8a457401d8be93cfc32",
            "unexpected Qt inputs")
    rows, times = json.loads(raw), json.loads(clock)
    objects = {row["output"] for row in rows}
    require(set(times) == {"gcc", "igcc", "clang"} and len(objects) == len(rows) == 8691
            and all(set(t) == objects for t in times.values()), "unmatched target names")
    require(all(0 <= a <= b for t in times.values() for a, b in t.values()), "timestamps")
    return rows, times, dict(commands=sha(raw), intervals=sha(clock), modules=sha(MANIFEST.read_bytes()))


def kind(file):
    if file.startswith(SRC):
        return "source"
    require(file.startswith(OUT), "unknown tree")
    name = Path(file).name
    if name == "mocs_compilation.cpp":
        return "mocs"
    if name.startswith("moc_"):
        return "moc"
    if name.startswith("qrc_"):
        return "resources"
    if "/qmlcache/" in file:
        return "qml-loader" if name.endswith("qmlcache_loader.cpp") else "qml-cache"
    if "qmltyperegistrations" in name:
        return "qml-types"
    return "other"


def cost(indexes, rows, times):
    keys = [rows[i]["output"] for i in indexes]
    require(len(set(keys)) == len(keys), "overlap")
    return dict(commands=len(keys), ms={name: sum(t[k][1]-t[k][0] for k in keys) for name, t in times.items()})


def extract(git, rows):
    # Read only the files named in the database and adjacent .h files.
    # Never check out a tree. Only regular blobs at the pinned revision qualify.
    paths = defaultdict(set)
    for r in rows:
        if kind(r["file"]) == "source" and r["file"].endswith(".cpp"):
            module, leaf = r["file"][len(SRC):].split("/", 1)
            paths[module].update((leaf, leaf[:-4]+".h"))
    revs = {r["dest"][4:]: r["commit"] for r in json.loads(MANIFEST.read_text())
            if r["dest"].startswith("src/")}
    require(paths.keys() == revs.keys(), "incomplete modules")
    result = {}
    summary = sha256()
    for module, rev in sorted(revs.items()):
        require(re.fullmatch("qt[a-z]+", module) and re.fullmatch("[a-f0-9]{40}", rev), "revision")
        cmd = ["git", "--no-replace-objects", "--git-dir", str(git/(module+".git"))]
        tree = subprocess.check_output([*cmd, "ls-tree", "-r", "-z", rev])
        wanted = []
        for line in tree.rstrip(b"\0").split(b"\0"):
            meta, name = line.split(b"\t", 1)
            name = name.decode()
            if name not in paths[module]:
                continue
            mode, entry, oid = meta.split()
            if entry == b"blob" and mode in (b"100644", b"100755"):
                wanted.append((oid, SRC+module+"/"+name))
        with TemporaryFile() as inp:
            for oid, _ in wanted:
                inp.write(oid+b"\n")
            inp.seek(0)
            with subprocess.Popen([*cmd, "cat-file", "--batch"], stdin=inp, stdout=subprocess.PIPE) as proc:
                f = proc.stdout
                for oid, name in wanted:
                    git_id, typ, size = f.readline().split()
                    require(git_id == oid and typ == b"blob", "unexpected Git entry")
                    content = f.read(int(size))
                    require(len(content) == int(size) and f.read(1) == b"\n", "truncated blob")
                    summary.update(name.encode()+b"\0"+sha256(content).digest())
                    if 0 < len(content) <= plan.MAX_SOURCE:
                        result[name] = content[:8193]
                require(f.read() == b"" and proc.wait() == 0, "Git batch")
    return result, summary.hexdigest()


def disjoint(members):
    seen = set()
    selected = []
    for indexes in sorted(members.values(), key=lambda row: (-len(row), row)):
        trial = [x for x in indexes if x not in seen]
        if len(trial) >= 2:
            selected.append(trial)
            seen.update(trial)
    return selected


def groups(rows, data):
    # Static scenarios only. None of these command strings is executed.
    # Even when trying a broader option set, retain every flag in the key.
    choices = {k: defaultdict(list) for k in MODES}
    count = Counter(r["file"] for r in rows)
    for i, r in enumerate(rows):
        src = r["file"]
        if not src.endswith(".cpp") or count[src] != 1:
            continue
        t = kind(src)
        if t not in ("source", "qml-cache"):
            continue
        args = shlex.split(r["command"])
        if args[-4:] != ["-o", r["output"], "-c", src]:
            continue
        key = (str(Path(src).parent), r["directory"], tuple(args[:-4]))
        if t == "qml-cache":
            choices["qml-plan"][key].append(i)
            continue
        if src not in data:
            continue
        buf = data[src]
        first = next(headers(buf), None)
        if first:
            token, end = first
            choices["quote" if token.startswith(b'"') else "angle"][key, buf[:end]].append(i)
        outer = plan.OUTER.match(buf)
        if not outer or outer.end() >= min(len(buf), 8192) or not plan.BASENAME.fullmatch(Path(src).name):
            continue
        hname = src[:-4]+".h"
        h = data.get(hname, b"")
        inner = plan.INNER.match(h) if outer[2] == Path(hname).name.encode() else None
        for which in ("lab", "hardened"):
            try:
                plan.flags(args if which == "lab" else [a for a in args if a not in HARDENING], src)
            except ValueError:
                continue
            choices[which]["first", key, outer[0]].append(i)
            if inner and inner.end() < min(len(h), 8192):
                choices[which]["nested", key, outer[1], inner[0]].append(i)
    return {k: disjoint(v) for k, v in choices.items()}


def stats(rows, times, blocks):
    require(set(blocks) == set(MODES), "scenarios")
    categories = {k: cost([i for i, r in enumerate(rows) if kind(r["file"]) == k], rows, times) for k in BUCKETS}
    all_rows = cost(range(len(rows)), rows, times)
    require(sum(r["commands"] for r in categories.values()) == len(rows)
            and all(sum(r["ms"][k] for r in categories.values()) == v for k, v in all_rows["ms"].items()),
            "time accounting")
    bins = {}
    require(groups(rows, {})["qml-plan"] == blocks["qml-plan"], "incomplete QML groups")
    for name, sets in blocks.items():
        require(sets, "empty scenario")
        for g in sets:
            require(len(g) >= 2 and g == sorted(set(g)) and all(type(i) is int and 0 <= i < len(rows) for i in g),
                    "invalid indices")
            require(all(kind(rows[i]["file"]) == ("qml-cache" if name == "qml-plan" else "source") for i in g),
                    "wrong group")
            require(len({(rows[i]["directory"], str(Path(rows[i]["file"]).parent),
                          tuple(shlex.split(rows[i]["command"])[:-4])) for i in g}) == 1, "mixed switches")
        selected = [i for g in sets for i in g]
        bins[name] = dict(groups=len(sets), largest=max(map(len, sets), default=0),
                          repeats=len(selected)-len(sets), **cost(selected, rows, times))
    return dict(total=all_rows, by_kind=categories, scenarios=bins)


def survey(directory, rows, times, ids):
    data, fingerprint = extract(directory, rows)
    blocks = groups(rows, data)
    matched = sum(row["file"] in data for row in rows)
    return dict(format=1, inputs=ids, fingerprint=fingerprint, matched_cpp=matched, blocks=blocks,
                results=stats(rows, times, blocks))


def summary(data):
    total = data["total"]["ms"]["igcc"]
    for name, data in [*data["by_kind"].items(), *data["scenarios"].items()]:
        print(f"{name:12} {data['commands']:4d} {100*data['ms']['igcc']/total:6.2f}%",
              f"{data['groups']} groups, {data['repeats']} repeats" if "groups" in data else "")


def verify(doc, rows, times, ids):
    expected = sum(kind(r["file"]) == "source" and r["file"].endswith(".cpp") for r in rows)
    require(doc["format"] == 1 and doc["inputs"] == ids and doc["fingerprint"] == SOURCE_SHA
            and doc["matched_cpp"] == expected == 4351, "different or missing source files")
    require(doc["results"] == stats(rows, times, doc["blocks"]), "stale survey")


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--git", type=Path, help="directory with one bare <module>.git per Qt module")
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    rows, times, ids = inputs()
    if args.write:
        require(args.git, "source commits required")
        doc = survey(args.git, rows, times, ids)
        verify(doc, rows, times, ids)
        REPORT.write_text(json.dumps(doc, sort_keys=True, indent=2)+"\n")
    else:
        doc = json.loads(REPORT.read_text())
        verify(doc, rows, times, ids)
        if args.git:
            require(survey(args.git, rows, times, ids) == doc, "different source tree")
    summary(doc["results"])
