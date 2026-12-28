#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Alternate independent g++ -c and resumed g++ -S plus g++ -c on actual edits."""
from argparse import ArgumentParser
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

import cases
from driver import Parent, compiler, digest, require, run

HERE = Path(__file__).resolve().parent
SOURCES = ("boundary.inc", "session.inc", "generate.py", "build", "trial.mk",
           "cases.py", "driver.py", "screen.py")
NAMES = ("cpp", *cases.EDITS)


def order(i):
    return ["direct", "resume"] if i % 2 else ["resume", "direct"]


def stats(record):
    start = record["setup_ns"]
    cold, *rows = record["runs"]
    direct, warm = (median(r[tag]["ns"] for r in rows) for tag in ("direct", "resume"))
    return dict(
        first_ns=cold["resume"]["ns"] + start,
        original_ns=cold["direct"]["ns"],
        direct_ns=direct,
        warm_ns=warm,
        ratio=round(direct / warm, 3),
        wins=sum(r["resume"]["ns"] < r["direct"]["ns"] for r in rows),
        sequence=round(sum(r["direct"]["ns"] for r in [cold, *rows]) /
                       (start + sum(r["resume"]["ns"] for r in [cold, *rows])), 3),
    )


def show(record):
    s = stats(record)
    print(record["case"], f"first {s['original_ns']/1e6:.1f} -> {s['first_ns']/1e6:.1f} ms",
          f"edits {s['direct_ns']/1e6:.1f} -> {s['warm_ns']/1e6:.1f} ms",
          f"{s['ratio']}x, series {s['sequence']}x, wins {s['wins']}/{len(record['runs'])-1}",
          f"parent {record['rss_kib']/1024:.1f} MiB", flush=True)


def screen(name, job, version, tool, rounds, reference=None):
    job.write(version(0))
    results = []
    with Parent(job, tool) as parent:
        record = dict(case=name, cut=job.cut, prefix=digest(version(0)[:job.cut]), runs=results,
                      rss_kib=parent.rss_kib, tokens=parent.tokens, setup_ns=parent.setup_ns,
                      assembly_prefix=parent.asm_offset)
        for i in range(rounds + 1):
            source = version(i)
            if i:
                job.write(source)
            row = dict(revision=i, source=digest(source), order=order(i))
            outputs = {}
            for side in row["order"]:
                p = job.direct(tool) if side == "direct" else parent.compile()
                p.success()
                row[side] = dict(ns=p.elapsed, **p.detail, **p.signatures())
                outputs[side] = p
            outputs["direct"].check(outputs["resume"])
            if name == "cpp":
                # A runtime check independent of object hashes.
                link = run([tool, job.obj, "-o", job.out/"example"], job.cwd)
                require(link.returncode == 0, f"link: {link.stderr[-500:]!r}")
                result = run([job.out/"example"], job.cwd)
                row["returncode"] = result.returncode
                require(result.returncode == 2 * (7 + i) + 3 and not result.stdout and not result.stderr,
                        "program behavior")
            results.append(row)
    # Validate the timing data before any optional, slower comparison.
    require(len({r["direct"]["obj"] for r in results}) == len(results),
            f"edits did not produce distinct objects: {name}")
    show(record)
    if reference:
        for i, row in enumerate(results):
            job.write(version(i))
            p = job.direct(reference).success()
            row["reference"] = dict(ns=p.elapsed, **p.signatures())
            require(all(row["direct"][k] == v for k, v in p.signatures().items()),
                    (name, i, "separate reference mismatch", row["direct"], row["reference"]))
    return record


def fingerprints():
    return {name: digest((HERE/name).read_bytes()) for name in SOURCES}


def measure(args):
    names = args.cases or list(NAMES)
    require(len(set(names)) == len(names), "duplicate case")
    tool = args.tool.absolute()
    ref = args.reference.absolute() if args.reference else None
    doc = dict(format=1, pch=False, object_cache=False, version="16.2.0",
               compiler=compiler(tool), reference=compiler(ref) if ref else None,
               rounds=args.rounds, scripts=fingerprints(), skipped=cases.SKIP,
               archive=cases.ARCHIVE if any(k != "cpp" for k in names) else None, records=[])
    partial = args.output.with_suffix(".partial.json")
    require(not partial.exists() and not args.output.exists(), "result exists")
    with TemporaryDirectory() as tmp:
        for name, job, version in cases.inputs(Path(tmp).resolve(), names, args.archive):
            print("start", name, flush=True)
            doc["records"].append(screen(name, job, version, tool, args.rounds, ref))
            partial.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n")
    require({r["case"] for r in doc["records"]} == set(names), "missing input")
    partial.rename(args.output)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("tool", type=Path, help="path to resume/cxx")
    parser.add_argument("output", type=Path)
    parser.add_argument("--reference", type=Path, help="also validate against another 16.2 driver")
    parser.add_argument("--rounds", type=int, choices=(1, 2, 4, 6, 8, 10, 12, 16, 20), default=4)
    parser.add_argument("--cases", choices=NAMES, nargs="+")
    parser.add_argument("--archive", type=Path)
    measure(parser.parse_args())
