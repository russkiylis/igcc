#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise scan and optional bench on the archived Qt Creator compilation database."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
import lzma
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from plan import scan, need

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"review"))
import prefixes
# Reuse the extraction helper without importing this file as "creator".
import importlib.util
sys.path.insert(0, str(HERE.parent/"experiments/siblings"))
spec = importlib.util.spec_from_file_location("source_archive", HERE.parent/"experiments/siblings/creator.py")
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)


def run_lab(cmd, command, database, report, *args):
    r = subprocess.run([*cmd, command, database, "--output", report, *args],
                       capture_output=True, timeout=1800, text=True)
    need(r.returncode == 0, r.stderr[-1000:])
    if command == "bench":
        print(r.stdout.strip(), flush=True)
    return json.loads(report.read_text())


def check(archive, command, chosen, pairs, system):
    with TemporaryDirectory() as d:
        root = Path(d).resolve()
        helper.unpack(root, archive)
        content = lzma.decompress(prefixes.PLAN.read_bytes())
        need(sha256(content).hexdigest() == prefixes.PLAN_SHA, "changed plan")
        # Replace only the old absolute sandbox prefix. Keep every row.
        database = root/"compile_commands.json"
        need(" " not in str(root), "use a scratch path without spaces for the pinned plan")
        database.write_bytes(content.replace(prefixes.WORK.encode(), (str(root)+"/").encode()))
        report = run_lab(command, "scan", database, root/"scan.json")
        groups, facts = scan(database)
        need(report["scan"] == facts, "installed scanner differs")
        sizes = Counter((g.mode, len(g.units)) for g in groups)
        compact = {k: v for k, v in facts.items() if k not in ("database_sha256", "candidates")}
        compact["histogram"] = [dict(mode=m, files=n, groups=v) for (m, n), v in sorted(sizes.items())]
        compact["archive"] = prefixes.ARCHIVE_SHA
        compact["plan"] = prefixes.PLAN_SHA
        compact["version"] = report["version"]
        print(f"{facts['commands']} commands, {facts['groups']} disjoint groups, "
              f"{facts['potential_repeats']} possible repeats", flush=True)
        outcome = dict(format=1, scan=compact, samples={})
        for tag in chosen:
            folder, mode, n, limit = {
                "sdk": ("src/tools/sdktool", "nested", 17, 17),
                "utils": ("src/libs/utils", "nested", 79, 8),
                "lua": ("src/plugins/lua/bindings", "literal", 14, 4),
                "cpp": ("src/libs/3rdparty/cplusplus", "nested", 20, 8),
            }[tag]
            g, = (g for g in groups if g.units[0].path.parent == root/"ide"/folder
                  and g.mode == mode and len(g.units) == n)
            print(tag, n, flush=True)
            options = ["--files", str(limit), "--group", g.key, "--pairs", str(pairs)]
            if system:
                options.append("--system-gcc")
            sample = run_lab(command, "bench", database, root/(tag+".json"), *options)
            need(sample["files"] == limit and sample["mode"] == mode and sample["id"] == g.key
                 and sample["database_sha256"] == facts["database_sha256"], "wrong group")
            outcome["samples"][tag] = sample
        return outcome


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--lab", type=Path, help="installed package entry point")
    cli.add_argument("--pairs", type=int, default=2)
    cli.add_argument("--groups", nargs="+", choices=("sdk", "utils", "lua", "cpp"), default=[])
    cli.add_argument("--system-gcc", action="store_true")
    args = cli.parse_args()
    need(not args.output.exists(), "existing report")
    if args.groups:
        need(args.lab is not None, "benchmark the installed package")
    command = [args.lab.absolute()] if args.lab else [sys.executable, "-I", "-B", HERE/"main.py"]
    data = check(args.archive, command, args.groups, args.pairs, args.system_gcc)
    with args.output.open("x") as stream:
        json.dump(data, stream, indent=2, sort_keys=True)
        stream.write("\n")
