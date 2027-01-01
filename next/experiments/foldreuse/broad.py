#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compile 2,048 additional GNU probes in eight resumable, independently verified chunks."""
from argparse import ArgumentParser
from base64 import b64decode
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import gzip
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import audit

PIN = "d2b2996dc00c9f87068be49c63bb620e6dd6cb83e9f390076fd0c2aa92b52e22"
SIZE = 2527142
CHUNK = 256
COMMON = ["-quiet", "-nostdinc", "-D_GNU_SOURCE", "-frandom-seed=foldreuse",
          "-fdiagnostics-color=never"]


def load(path):
    with gzip.open(path, "rb") as stream:
        data = stream.read(SIZE + 1)
    if len(data) != SIZE or sha256(data).hexdigest() != PIN:
        raise ValueError("expected the pinned 2,048-case archive from broad_inputs.py")
    rows = json.loads(data)
    # Distribute the dialects across chunks by a fixed permutation of names.
    names = sorted(rows, key=lambda name: sha256(name.encode()).digest())
    return [(name, b64decode(rows[name][0], validate=True), rows[name][1]) for name in names]


def check(record, selected):
    if "error" in record:
        return "failed"
    diag = record["diagnostics"]
    if (record["status"] not in (0, 1) or not audit.qt.digest(record["dep"])
            or (not record["status"] and not audit.qt.digest(record["asm"]))
            or len(diag) != (3 if selected else 2) or not all(map(audit.qt.digest, diag))
            or not set(diag) <= set(record["observed"])
            or set(record["counts"]) != (set(audit.NAMES) if selected else set())):
        raise ValueError("invalid product record")
    return "exact" if len(set(diag)) == 1 else "variant"


def stats(results, cases, stride):
    if set(results) != {row[0] for _, row in cases}:
        raise ValueError("chunk coverage mismatch")
    totals = Counter()
    for i, (name, body, _) in cases:
        record = results[name]
        if record["source"] != sha256(body).hexdigest():
            raise ValueError(("input digest mismatch", name))
        selected = bool(stride and i % stride == 0)
        status = check(record, selected)
        totals[status] += 1
        if status != "failed":
            totals["audited"] += selected
            totals["rejected" if record["status"] else "compiled"] += 1
    return totals


def trial(item, images, stride, parent):
    i, (name, body, flags) = item
    selected = images if stride and i % stride == 0 else images[:2]
    with TemporaryDirectory(dir=parent) as folder:
        work = Path(folder)
        source = Path("case.cc")
        (work / source).write_bytes(body)
        try:
            result = audit.compare(selected, [*COMMON, *flags], source, work)
        except (ValueError, subprocess.TimeoutExpired) as exc:
            result = {"error": str(exc)[:800]}
        result["source"] = sha256(body).hexdigest()
    return name, result


def main():
    cli = ArgumentParser(description=__doc__)
    for field in ("control", "lean", "cases", "out"):
        cli.add_argument(field, type=Path)
    cli.add_argument("--audit", type=Path)
    cli.add_argument("--audit-every", type=int, default=8)
    cli.add_argument("--jobs", type=int, choices=range(1, 13), default=2)
    cli.add_argument("--chunks", nargs="+", type=int, choices=range(8), default=list(range(8)))
    args = cli.parse_args()
    if len(set(args.chunks)) != len(args.chunks) or args.audit_every not in range(1, CHUNK + 1):
        cli.error("unique chunk numbers and an audit interval between 1 and 256 required")
    stride = args.audit_every if args.audit else 0
    archive = list(enumerate(load(args.cases)))
    images = [p.resolve(strict=True) for p in (args.control, args.lean, args.audit) if p]

    def hashes():
        return [audit.qt.cc.digest(p) for p in images]

    initial = hashes()
    if len(set(initial)) != len(initial):
        cli.error("need distinct compiler images")
    root = args.out.resolve()
    root.mkdir(mode=0o700, exist_ok=True)
    total = Counter()
    with ThreadPoolExecutor(args.jobs) as pool:
        for index in args.chunks:
            group = archive[CHUNK * index:CHUNK * (index + 1)]
            output = root / f"chunk-{index}.json"
            meta = dict(inputs=PIN, images=initial, chunk=index, stride=stride, common=COMMON)
            if output.exists():
                saved = json.loads(output.read_bytes())
                if saved["config"] != meta:
                    raise ValueError(("different configuration in output directory", index))
                results = saved["results"]
            else:
                results = dict(pool.map(lambda row: trial(row, images, stride, root), group))
                stats(results, group, stride)
                if hashes() != initial:
                    raise ValueError("compiler changed during run")
                with output.open("x") as stream:
                    json.dump(dict(config=meta, results=results), stream, separators=(",", ":"))
                    stream.write("\n")
            counts = stats(results, group, stride)
            print("chunk", index, dict(counts), flush=True)
            for name, record in results.items():
                if "error" in record:
                    print(name, record["error"][:300], flush=True)
            total.update(counts)
    print("total", dict(total), flush=True)
    return int(bool(total["failed"]))


if __name__ == "__main__":
    raise SystemExit(main())
