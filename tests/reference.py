#!/usr/bin/env python3
"""Freeze and validate a native Debian GCC reference for repeated candidate runs."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import platform
import stat
import subprocess

import compare_runs
import scope_suites
import selected

HERE = Path(__file__).resolve().parent
FAMILIES = {"core": selected.GROUPS, "scopes": scope_suites.SCOPE}
SCRIPTS = ("selected.py", "dejagnu", "compare_sums.py", "compare_runs.py", "scope_suites.py")
PROGRAMS = ("gcc", "g++", "ld", "as", "ar", "nm", "objdump", "readelf", "runtest", "expect")
PACKAGES = ("gcc-14", "g++-14", "gcc-14-source", "binutils", "libc6", "libc6-dev",
            "libstdc++6", "libstdc++-14-dev", "libgcc-14-dev", "libgomp1", "dejagnu",
            "expect", "tcl8.6", "linux-libc-dev", "gcc", "g++", "mold")
ENV = {"PATH": "/usr/bin:/bin", "LC_ALL": "C"}


def sha(path, size=None):
    with path.open("rb") as f:
        if size is not None and size < 65536:
            return hashlib.sha256(f.read()).hexdigest()
        return hashlib.file_digest(f, "sha256").hexdigest()


def tree_digest(root):
    """Name, kind, mode and contents of the complete suite, excluding mtimes."""
    h = hashlib.sha256()
    count = 0
    for d, dirs, files in os.walk(root, onerror=raise_oserror):
        dirs.sort()
        for name in sorted(dirs + files):
            f = Path(d)/name
            info = f.lstat()
            h.update(os.fsencode(f.relative_to(root))+b"\0"+str(info.st_mode).encode()+b"\0")
            if stat.S_ISREG(info.st_mode):
                h.update(sha(f, info.st_size).encode())
                count += 1
            elif stat.S_ISLNK(info.st_mode):
                target = f.resolve(strict=True)
                if not target.is_relative_to(root):
                    raise ValueError(f"external testsuite symlink {f}")
                h.update(os.fsencode(os.readlink(f)))
            elif not stat.S_ISDIR(info.st_mode):
                raise ValueError(f"special file in testsuite {f}")
            h.update(b"\0")
    if not count:
        raise ValueError("empty suite")
    return {"files": count, "sha256": h.hexdigest()}


def raise_oserror(err):
    raise err


def command(*cmd):
    return subprocess.check_output(cmd, env=ENV, text=True).strip()


def fingerprint(src):
    suite = (src/"gcc/testsuite").resolve(strict=True)
    paths = [Path("/usr/bin")/p for p in PROGRAMS]
    for driver, exe in (("gcc", "cc1"), ("g++", "cc1plus"), ("gcc", "lto1"),
                        ("g++", "g++-mapper-server"), ("gcc", "collect2")):
        paths.append(Path(command(driver, "-print-prog-name="+exe)))
    if any(not p.is_absolute() for p in paths):
        raise ValueError("relative program name")
    records = command("dpkg-query", "-W", "-f=${binary:Package}\t${Version}\n", *PACKAGES)
    return dict(schema=1, architecture=platform.machine(), kernel=platform.release(),
                triplet=command("gcc", "-dumpmachine"), packages=records.splitlines(),
                scripts={p: sha(HERE/p) for p in SCRIPTS},
                tools={str(p): sha(p) for p in paths}, testsuite=tree_digest(suite),
                families={k: {n: list(args) for n, args in fam.items()} for k, fam in FAMILIES.items()})


@contextmanager
def use(family):
    old = compare_runs.GROUPS
    try:
        compare_runs.GROUPS = FAMILIES[family]
        yield
    finally:
        compare_runs.GROUPS = old


def summarize(mapping):
    counts = Counter()
    for outcomes in mapping.values():
        for name, count in outcomes.items():
            counts[name.partition(b":")[0].decode()] += count
    return dict(sorted(counts.items()))


def check_tools(raw, family, expected):
    for name in FAMILIES[family]:
        recorded = (raw/name/"tools.sha256").read_text().splitlines()
        tools = dict(line.split("  ", 1)[::-1] for line in recorded)
        if len(recorded) != 4 or {Path(k).name for k in tools} != {"gcc", "g++", "cc1", "cc1plus"}:
            raise ValueError("expected a stock reference in "+name)
        if any(expected.get(path) != digest for path, digest in tools.items()):
            raise ValueError("compiler changed in "+name)


def check_candidate(raw, family, stock):
    first = None
    for name in FAMILIES[family]:
        lines = (raw/name/"tools.sha256").read_text().splitlines()
        tools = dict(line.split("  ", 1)[::-1] for line in lines)
        if len(lines) != 4 or {Path(k).name for k in tools} != {"igcc", "ig++", "cc1", "cc1plus"}:
            raise ValueError("expected igcc candidate in "+name)
        if first is None:
            first = tools
            for path, value in first.items():
                if not Path(path).is_absolute() or sha(Path(path)) != value or value in stock.values():
                    raise ValueError("candidate unverified or identical to stock: "+path)
        elif first != tools:
            raise ValueError("candidate changed in "+name)
    return first


def freeze(src, out, core, scopes):
    data = fingerprint(src)
    out.mkdir(parents=True, exist_ok=False)
    data["outcomes"] = {}
    for k, raw in (("core", core), ("scopes", scopes)):
        check_tools(raw, k, data["tools"])
        dest = out/(k+".tsv.gz")
        with use(k):
            groups = compare_runs.export(raw, dest)
            if compare_runs.load_records(dest) != groups:
                raise ValueError("failed reference export")
        data["outcomes"][k] = dict(sha256=sha(dest), counts=summarize(groups))
    (out/"manifest.json").write_text(json.dumps(data, indent=2, sort_keys=True)+"\n")
    print("Stored", data["testsuite"], data["outcomes"])


def read(out, family):
    manifest = json.loads((out/"manifest.json").read_text())
    path = out/(family+".tsv.gz")
    report = manifest["outcomes"][family]
    if sha(path) != report["sha256"]:
        raise ValueError("damaged reference "+family)
    with use(family):
        records = compare_runs.load_records(path)
    if summarize(records) != report["counts"]:
        raise ValueError("wrong reference totals "+family)
    return records


def verify(src, out):
    expected = json.loads((out/"manifest.json").read_text())
    del expected["outcomes"]
    actual = fingerprint(src)
    if expected != actual:
        changes = sorted(k for k in expected.keys()|actual.keys() if expected.get(k) != actual.get(k))
        raise ValueError("refresh GCC reference, changed: "+", ".join(changes))
    for family in FAMILIES:
        print(family, summarize(read(out, family)))
    print("Reference inputs and toolchain match")


def compare(out, family, raw, dest):
    reference = read(out, family)
    manifest = json.loads((out/"manifest.json").read_text())
    tools = check_candidate(raw, family, manifest["tools"])
    with use(family):
        actual = compare_runs.export(raw, dest)
        if compare_runs.load_records(dest) != actual:
            raise ValueError("candidate export")
    for name in reference:
        missing = reference[name]-actual[name]
        added = actual[name]-reference[name]
        if missing or added:
            print(name, "missing", missing.total(), "added", added.total())
    if reference != actual:
        raise ValueError("different outcome records")
    print(family, "same outcomes", summarize(actual), tools)


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("directory", type=Path)
    cmd = p.add_subparsers(dest="command", required=True)
    create = cmd.add_parser("freeze")
    create.add_argument("core", type=Path)
    create.add_argument("scopes", type=Path)
    cmd.add_parser("check")
    check = cmd.add_parser("compare")
    check.add_argument("family", choices=FAMILIES)
    check.add_argument("candidate", type=Path)
    check.add_argument("export", type=Path)
    args = p.parse_args()
    if args.command == "freeze":
        freeze(args.source, args.directory, args.core, args.scopes)
    else:
        verify(args.source, args.directory)
        if args.command == "compare":
            compare(args.directory, args.family, args.candidate, args.export)


if __name__ == "__main__":
    main()
