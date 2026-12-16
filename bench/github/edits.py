#!/usr/bin/env python3
"""Alternating changes to a shared copy of pinned upstream sources, never a user's checkout."""
import argparse
from collections import defaultdict
from hashlib import sha256
from itertools import permutations
import json
import math
import os
from pathlib import Path
import re
from statistics import median
import subprocess
import time


BASE = {
    "real": "src/qtdeclarative/examples/quickcontrols",
    "ide": "ide/src/libs/tracing",
}
MARK = 'Q_OBJECT\n    Q_CLASSINFO("Revision", "{n}")'
EDITS = {
    "real": [
        ("cpp", "gallery/gallery.cpp", "3824c5509f09b2d50dc1b7ee260047f3834fc2cc3371b3622b52b7010aad826d",
         'setApplicationName("Gallery")', 'setApplicationName("Gallery {n}")'),
        ("qml", "gallery/gallery.qml", "1a1e949858e54706680a381bc4a9939c7fb28d742e5f4c95a4a2e61ae184b12e",
         "width: 360", "width: 36{n}"),
        ("header", "contactlist/contactmodel.h", "9b0d070c01ca152362fec78842fb5b7d6a88ad34ffee094ea195b0c77f497381",
         "Q_OBJECT", MARK),
    ],
    "ide": [
        ("cpp", "timelineformattime.cpp", "a6e260cbe95eb9b1290315e1b3dd638e15f4c8ae83bc967988610860803fafab",
         "int round = 1", "int round = 1 + {n}"),
        ("qml", "qml/CategoryLabel.qml", "3cba0dfc272cd4e59dc0891691f66ebffbf76ad528488fd1e2d1e5be80f8054b",
         "delay: 1000", "delay: 100{n}"),
        ("header", "timelinemodel.h", "103ca96d90326f09dedcbdb59e4b176bca701daeb105f17ee3962ee6871fc5b6",
         "Q_OBJECT", MARK),
    ],
}


def require(ok, detail):
    if not ok:
        raise ValueError(str(detail))


def digest(data):
    return sha256(data).hexdigest()


def sources(project):
    originals = {}
    for _, name, expected, key, _ in EDITS[project]:
        p = Path(BASE[project]) / name
        require(not p.is_symlink() and p.resolve().is_relative_to(Path.cwd()), p)
        original = p.read_bytes()
        require(digest(original) == expected and original.count(key.encode()) == 1, name)
        originals[p] = original
    return originals


def install(p, data, previous):
    require(p.read_bytes() == previous, f"Source changed concurrently: {p}")
    tmp = p.with_name(p.name + ".igcc-tmp")
    with tmp.open("xb") as out:
        out.write(data)
    tmp.chmod(p.stat().st_mode & 0o777)
    tmp.replace(p)


def run(project, target, driver, out):
    folder = project + "-" + driver
    env = dict(os.environ, LC_ALL="C", CCACHE_DISABLE="1", IGCC_CACHE="0",
               QT_QPA_PLATFORM="offscreen", NINJA_STATUS="[%f/%t %e] ")
    start = time.monotonic_ns()
    goals = target if isinstance(target, list) else [target]
    r = subprocess.run(["ninja", "-C", folder, "-j10", *goals], env=env,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    wall = round((time.monotonic_ns() - start) / 1e6, 3)
    out.write_bytes(r.stdout)
    require(r.returncode == 0, out)
    text = r.stdout.decode("utf8", "replace")
    objects = sorted(re.findall(r"(?m)^\[\d+/\d+ [0-9.]+\] Building C(?:XX)? object (.*\.o)$", text))
    links = re.findall(r"(?m)^\[\d+/\d+ [0-9.]+\] Linking (.+)$", text)
    return dict(driver=driver, ms=wall, objects=objects, links=links, sha256=digest(r.stdout))


GNU = ("gcc", "igcc")
ALL = GNU + ("clang",)
ORDERS = tuple(permutations(ALL))


def order(three, index, n, step):
    if not three:
        return GNU[::1 if index % 2 == 0 else -1]
    # Rotate the six permutations independently for each edit kind. Each
    # compiler goes first, second and third exactly twice per kind.
    if n:
        return ORDERS[(n - 1 + 2 * ("cpp", "qml", "header").index(step)) % 6]
    return ORDERS[index % 6]


def verify(report):
    project = report["project"]
    rounds = report["rounds"]
    three = "triples" in report
    require(three != ("pairs" in report), "ambiguous report")
    drivers = ALL if three else GNU
    require(rounds == 6 if three else rounds in (2, 4, 6, 8), rounds)
    expected = [(0, "idle")] + [(n, step) for n in range(1, rounds+1)
                                for step, *_ in EDITS[project]] + [(0, "restore"), (0, "end")]
    rows = report["triples" if three else "pairs"]
    require([(x["round"], x["step"]) for x in rows] == expected, "incomplete sequence")
    times = defaultdict(lambda: defaultdict(list))
    for i, row in enumerate(rows):
        step = row["step"]
        samples = row["samples"]
        require(tuple(s["driver"] for s in samples) == order(three, i, row["round"], step),
                "driver order")
        a = samples[0]
        require(all(a["objects"] == b["objects"] and sorted(a["links"]) == sorted(b["links"])
                    for b in samples[1:]), step)
        if step in ("idle", "end"):
            require(not a["objects"] and not a["links"], step)
        else:
            require(a["objects"] and a["links"], step)
        for sample in samples:
            require(math.isfinite(sample["ms"]) and sample["ms"] > 0, step)
            times[step][sample["driver"]].append(sample["ms"])
    summary = {}
    for step, data in times.items():
        summary[step] = {d + "_ms": median(data[d]) for d in drivers}
    summary["new_edits"] = {d + "_ms": sum(summary[s][d + "_ms"] for s in ("cpp", "qml", "header"))
                            for d in drivers}
    for metrics in summary.values():
        metrics["speedup"] = metrics["gcc_ms"] / metrics["igcc_ms"]
    return summary


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("project", choices=EDITS)
    ap.add_argument("out", type=Path)
    ap.add_argument("--rounds", type=int, choices=(2, 4, 6, 8))
    ap.add_argument("--clang", action="store_true", help="Also build with Clang, six rounds")
    ap.add_argument("--target", action="append", help="Ninja goal, repeat for multiple goals (default all)")
    opts = ap.parse_args()
    goals = opts.target or ["all"]
    if len(set(goals)) != len(goals) or any(not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_./+-]*", g)
                                            or ".." in g for g in goals):
        ap.error("choose distinct Ninja targets")
    opts.target = goals[0] if len(goals) == 1 else goals
    if opts.clang and opts.rounds not in (None, 6):
        ap.error("Clang comparisons need six rounds")
    opts.rounds = opts.rounds or (6 if opts.clang else 4)
    project = opts.project
    originals = sources(project)
    prior = originals.copy()
    out = opts.out
    out.mkdir()
    for p, data in originals.items():
        (out / (p.name + ".original")).write_bytes(data)
    report = dict(project=project, rounds=opts.rounds, target=opts.target)
    rows = report["triples" if opts.clang else "pairs"] = []

    def measure(n, step):
        drivers = order(opts.clang, len(rows), n, step)
        items = [run(project, opts.target, d, out / f"{n}-{step}-{d}.log") for d in drivers]
        require(all(items[0]["objects"] == b["objects"] and sorted(items[0]["links"]) == sorted(b["links"])
                    for b in items[1:]), step)
        rows.append(dict(round=n, step=step, samples=items))
        (out / "edits.json").write_text(json.dumps(report, indent=2) + "\n")
        print(n, step, len(items[0]["objects"]), [(x["driver"], x["ms"]) for x in items], flush=True)

    measure(0, "idle")
    require(all(not s["objects"] and not s["links"] for s in rows[0]["samples"]),
            "build is not up to date")
    try:
        for n in range(1, opts.rounds + 1):
            for step, name, _, old, replacement in EDITS[project]:
                p = Path(BASE[project]) / name
                new = originals[p].replace(old.encode(), replacement.format(n=n).encode())
                install(p, new, prior[p])
                prior[p] = new
                measure(n, step)
    finally:
        for p, data in originals.items():
            if prior[p] != data:
                install(p, data, prior[p])
        require(sources(project) == originals, "restore failed")
    measure(0, "restore")
    measure(0, "end")
    print(json.dumps(verify(report), indent=2))


if __name__ == "__main__":
    main()
