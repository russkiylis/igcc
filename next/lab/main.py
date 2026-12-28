#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure header sharing on isolated copies of outputs from a trusted CMake project."""
from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from plan import candidates, need, scan

VERSION = "0.5.1~lab1"


def save(destination, doc):
    if destination:
        # Never truncate an old report or follow a destination symlink.
        raw = (json.dumps(doc, indent=2, sort_keys=True, allow_nan=False)+"\n").encode()
        with os.fdopen(os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
            f.write(raw)


def largest(groups, key):
    need(groups, "no compatible groups in this database")
    if key is None:
        return groups[0]
    found = [g for g in groups if g.key == key]
    need(len(found) == 1, "unknown group, rescan the database")
    return found[0]


def summary(doc):
    print(f"{doc['mode']} group • {doc['files']} sources • {len(doc['pairs'])} pairs • one job")
    print(f"Same research engine  {doc['direct_ns']/1e9:.3f} -> {doc['shared_ns']/1e9:.3f} s"
          f"   {doc['ratio']:.3f}x   {doc['refusals']} fallbacks")
    print(f"Released igcc 16.2    {doc['released']['ns']/1e9:.3f} s (single control)")
    if "system" in doc:
        print(f"System GCC {doc['system']['version']}    {doc['system']['ns']/1e9:.3f} s (single timing)")
    print("Object, dependency and diagnostic bytes matched released igcc. No linking or installation.")


def demo(pairs):
    from measure import bench
    with TemporaryDirectory(prefix="igcc-demo-") as td:
        root = Path(td).resolve()
        (root/"common.hpp").write_text("#pragma once\n#include <algorithm>\n#include <string>\n"
                                       "#include <vector>\n#include <map>\n#include <memory>\n")
        rows = []
        for i, name in enumerate(("alpha", "beta", "gamma", "delta", "epsilon", "zeta")):
            src = root/(name+".cpp")
            h = root/(name+".h")
            h.write_text('#pragma once\n#include "common.hpp"\n'+f'struct Item{i} {{ int code; }};\n')
            src.write_text(f'#include "{name}.h"\n'
                           f'int f{i}(std::vector<int> &v) {{return v.at({i});}}\n')
            rows.append(dict(directory=td, file=str(src), arguments=[
                "g++", "-O0", "-std=c++20", "-c", str(src), "-o", "unused.o"]))
        group = largest(candidates(rows)[0], None)
        return bench(group, 6, pairs)


def main():
    cli = ArgumentParser(prog="igcc-lab", description=__doc__)
    cli.add_argument("--version", action="version", version="%(prog)s "+VERSION)
    sub = cli.add_subparsers(dest="action", required=True)
    for name, title in [("scan", "read a compilation database and source prefixes without running commands"),
                        ("bench", "time a group in a trusted, idle source and build tree"),
                        ("demo", "build six temporary C++ files with no external project")]:
        cmd = sub.add_parser(name, help=title, description=title)
        if name != "demo":
            cmd.add_argument("database", type=Path, help="path to compile_commands.json")
        if name == "bench":
            cmd.add_argument("--group", help="group ID from scan, defaults to the largest")
            cmd.add_argument("--files", type=int, default=6, metavar="N", help="limit 2–64, default 6")
            cmd.add_argument("--system-gcc", action="store_true", help="add a single /usr/bin/g++ timing")
        if name != "scan":
            cmd.add_argument("--pairs", type=int, default=2, metavar="N", help="1–8 pairs, default 2")
        else:
            cmd.add_argument("--list", action="store_true", help="print all IDs and source paths locally")
        cmd.add_argument("--output", type=Path, help="create a new private JSON report with no source paths")
    args = cli.parse_args()
    if args.output:
        need(not os.path.lexists(args.output), "output already exists")
    if args.action == "demo":
        doc = demo(args.pairs)
        summary(doc)
    else:
        groups, record = scan(args.database)
        if args.action == "scan":
            doc = dict(format=1, scan=record)
            print(f"{record['commands']} commands • {record['grouped']} sources in {record['groups']} groups")
            print(f"At most {record['potential_repeats']} repeated prefixes after one setup per group.")
            print("Static estimate only. No compilation or speed prediction.")
            for g in (groups if args.list else groups[:8]):
                print(f"  {g.key}   {g.mode:<7}   {len(g.units)} files")
                if args.list:
                    for u in g.units:
                        print("    "+repr(str(u.path)))
            for why, n in record["excluded"].items():
                print(f"  Excluded {n} • {why}")
        else:
            from measure import bench
            g = largest(groups, args.group)
            doc = bench(g, args.files, args.pairs, args.system_gcc)
            doc["database_sha256"] = record["database_sha256"]
            summary(doc)
    doc["version"] = VERSION
    save(args.output, doc)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError, TimeoutError) as e:
        print("igcc-lab:", e, file=sys.stderr)
        sys.exit(2)
