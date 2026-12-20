#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Audit a finished Qt pair before editing sources. No build files are modified."""
from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from subprocess import PIPE, Popen, run
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
from qt_build import compare, require, sha

DRIVERS = ("gcc", "igcc")
KINDS = ("identical", "same_after_objcopy", "same_disassembly", "different_disassembly")
CORE = "qtbase/lib/libQt6Core.so.6"


def output(folder, *command):
    return run(command, check=True, cwd=folder, env=dict(PATH="/usr/bin:/bin", LC_ALL="C"),
               capture_output=True).stdout


def listing(work):
    folder, name = work
    # GCC can produce hundreds of thousands of symbols in one template-heavy
    # file. Do not keep the listing in memory for each concurrent worker.
    h = sha256()
    with Popen(["objdump", "-drw", name], cwd=folder, stdout=PIPE,
               env=dict(PATH="/usr/bin:/bin", LC_ALL="C")) as proc:
        with proc.stdout:
            for chunk in iter(lambda: proc.stdout.read(256 * 1024), b""):
                h.update(chunk)
        require(proc.wait() == 0, ("objdump failed", name))
    return h.digest()


def finish_classification(pool, folders, initial):
    # Start the largest jobs first, including both halves of a pair. Keep
    # the original order for the audit digest, independent of scheduling.
    names = [name for name, stage, _ in initial if stage is None]
    names.sort(key=lambda name: -(folders[0]/name).stat().st_size)
    tasks = [(folder, name) for name in names for folder in folders]
    codes = dict(zip(tasks, pool.map(listing, tasks), strict=True))
    a, b = folders
    resolved = {name: 2 if codes[a, name] == codes[b, name] else 3 for name in names}
    return [(name, resolved.get(name, stage), raw) for name, stage, raw in initial]


def exports(folder):
    # Ignore addresses and function lengths. Retain symbol versions, binding,
    # visibility and the sizes of data objects. This is not an ABI verifier.
    records = []
    for line in output(folder, "readelf", "--dyn-syms", "--wide", CORE).decode().splitlines():
        columns = line.split()
        if len(columns) < 8 or not re.fullmatch("[0-9]+:", columns[0]):
            continue
        _, _, size, kind, binding, visible, section, name = columns[:8]
        if section == "UND" or binding == "LOCAL":
            continue
        records.append((name, kind, binding, visible, size if kind in ("OBJECT", "TLS") else ""))
    require(len(records) > 1000, "missing public symbols")
    return Counter(records)


def digest(rows):
    return sha256(json.dumps(sorted(rows), separators=(",", ":")).encode()).hexdigest()


def sample(root, summaries, jobs):
    folders = [root/("real-"+d) for d in DRIVERS]
    objects = []
    for directory, report in zip(folders, summaries):
        label = directory.name
        ninja = root/"results"/(label+".ninja_log")
        require(sha(ninja) == report["logs"][".ninja_log"] and sha(directory/CORE) == report["core_sha256"],
                "the measured build is no longer present")
        names = [line.split("\t")[3] for line in ninja.read_text().splitlines()[1:]]
        files = sorted(n for n in names if n.endswith(".o"))
        require(len(files) == len(set(files)) == report["timing"]["object_count"], "wrong Ninja log")
        require(all(not Path(n).is_absolute() and ".." not in Path(n).parts and not n.startswith("-")
                    and (directory/n).resolve(strict=True).is_relative_to(directory) for n in files),
                "unexpected output path")
        objects.append(files)
    require(objects[0] == objects[1], "the two builds compiled different inputs")

    def classify(name):
        raw = [sha(d/name) for d in folders]
        if raw[0] == raw[1]:
            return name, 0, raw
        with TemporaryDirectory() as scratch:
            path = Path(scratch)/"plain.o"
            clean = []
            for directory in folders:
                output(directory, "objcopy", "--remove-section=.comment", name, str(path))
                clean.append(sha(path))
                path.unlink()
            if clean[0] == clean[1]:
                return name, 1, raw
            return name, None, raw

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        initial = list(pool.map(classify, objects[0]))
        print("raw and normalized objects checked", len(initial), "need listings",
              sum(level is None for _, level, _ in initial), flush=True)
        rows = finish_classification(pool, folders, initial)
    hist = Counter(level for _, level, _ in rows)
    symbols = [exports(d) for d in folders]
    return dict(schema=2, differences={name: hashes for name, level, hashes in rows if level == 3},
                stages={key: hist[i] for i, key in enumerate(KINDS)},
                listing_examples=[name for name, level, _ in rows if level == 3][:12],
                objects=digest(rows), exports=[
                    dict(driver=d, count=s.total(), digest=digest(s.elements()), only_here=(s-other).total())
                    for d, s, other in zip(DRIVERS, symbols, reversed(symbols))],
                binutils={cmd: output(root, cmd, "--version").decode().splitlines()[0]
                          for cmd in ("readelf", "objcopy", "objdump")})


def verify(result, reports, summaries):
    require(result["schema"] in (1, 2) and result["summaries"] == list(map(sha, reports)), "stale reports")
    counts = result["stages"]
    require(set(counts) == set(KINDS) and all(type(n) is int and n >= 0 for n in counts.values()) and
            sum(counts.values()) == summaries[0]["timing"]["object_count"], "invalid counts")
    require(len(result["listing_examples"]) == min(12, counts[KINDS[-1]]) and
            all(not Path(n).is_absolute() and ".." not in Path(n).parts and n.endswith(".o")
                for n in result["listing_examples"]), "invalid examples")
    if result["schema"] == 2:
        differences = result["differences"]
        require(len(differences) == counts[KINDS[-1]] and
                sorted(differences)[:12] == result["listing_examples"], "missing objects with different code")
        for name, hashes in differences.items():
            require(not Path(name).is_absolute() and ".." not in Path(name).parts and name.endswith(".o")
                    and len(hashes) == len(set(hashes)) == 2
                    and all(re.fullmatch("[a-f0-9]{64}", value) for value in hashes), name)
    a, b = result["exports"]
    require((a["driver"], b["driver"]) == DRIVERS and
            all(0 <= d["only_here"] <= d["count"] and d["count"] > 1000 for d in (a, b)) and
            a["count"] - a["only_here"] == b["count"] - b["only_here"] and
            (a["digest"] == b["digest"]) == (a["only_here"] == b["only_here"] == 0), "export counts")
    print(counts, "QtCore exports", a["count"], b["count"], "unique", a["only_here"], b["only_here"])


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--build", type=Path)
    parser.add_argument("--results", type=Path, default=Path("results"))
    parser.add_argument("--jobs", type=int, default=2, choices=range(1, 9))
    args = parser.parse_args()
    root = args.build.resolve() if args.build else None
    reports = [(root/"results" if root else args.results)/f"real-{d}-summary.json" for d in DRIVERS]
    compare(reports)
    summaries = [json.loads(p.read_text()) for p in reports]
    if root:
        require(not args.output.exists() and os.geteuid() != 0, "use a new output and regular user")
        data = sample(root, summaries, args.jobs)
        data["summaries"] = list(map(sha, reports))
        verify(data, reports, summaries)
        with args.output.open("x") as out:
            out.write(json.dumps(data, sort_keys=True, indent=2)+"\n")
    else:
        verify(json.loads(args.output.read_text()), reports, summaries)
