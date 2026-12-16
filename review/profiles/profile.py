#!/usr/bin/env python3
"""Build a no-PCH Qt fixture as an ordinary user. Retain counts, never raw perf traces."""
from argparse import ArgumentParser
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile

HERE = Path(__file__).resolve().parent
FREQ = 997
MODES = {"syntax": ("-fsyntax-only",), "debug": ("-O0", "-g", "-c"), "opt": ("-O2", "-c")}


def compile_sample(args):
    if os.geteuid() == 0:
        raise ValueError("Run the compiler as the lab user")
    sys.path.insert(0, str(HERE.parent / "gc"))
    from audit import channel
    top = Path.cwd()
    front = (top / args.front).resolve()
    if not front.is_relative_to(top) or not (front / "cc1plus").is_file():
        raise ValueError("expected the unstripped compiler in the lab")
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "COMPILER_PATH": str(front),
           "SOURCE_DATE_EPOCH": "1797414000", "CCACHE_DISABLE": "1"}
    driver = "/usr/bin/g++-14"
    selected = sp.check_output([driver, "-print-prog-name=cc1plus"], text=True, env=env).strip()
    if not (front / "cc1plus").samefile(selected):
        raise ValueError("wrong front end")
    with tempfile.TemporaryDirectory(dir=top) as td:
        root = Path(td)
        unit = channel(top, root)
        env["TMPDIR"] = td
        cmd = [driver, *unit.flags, *MODES[args.mode], unit.source]
        if args.mode != "syntax":
            cmd += ["-o", root / "test.o"]
        for _ in range(args.rounds):
            sp.run(cmd, cwd=root, env=env, check=True)
        with (front / "cc1plus").open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        print(json.dumps(dict(program=digest, arch=os.uname().machine, mode=args.mode,
                              unit=unit.source.name, source=hashlib.sha256(unit.source.read_bytes()).hexdigest(),
                              rounds=args.rounds, pch=False, options=list(MODES[args.mode]))))


def parse(lines):
    groups, symbols = Counter(), Counter()
    lost = event = None
    for line in lines:
        if line.startswith("# Total Lost Samples:"):
            lost = int(line.split(":")[-1].strip())
        if "of event '" in line:
            event = line.split("of event '")[-1].split("'")[0]
        if not re.match(r"^\s*\d+\.\d+%\s*\|", line):
            continue
        parts = [s.strip() for s in line.split("|", 5)]
        if len(parts) < 5:
            raise ValueError("invalid perf fields")
        _, count, comm, dso, symbol = parts[:5]
        n = int(count)
        group = "other"
        if comm == "cc1plus":
            group = "cc1plus" if dso == "cc1plus" else "library"
            if group == "cc1plus":
                symbol = re.sub(r"^\[.\]\s*", "", symbol)
                if not symbol or symbol.startswith("0x") or "/" in symbol:
                    symbol = "[unresolved]"
                symbols[symbol] += n
        elif comm == "as":
            group = "assembler"
        groups[group] += n
    if lost is None or event != "cpu-clock:u" or groups["cc1plus"] < 100:
        raise ValueError(f"no usable profile, lost={lost} event={event} samples={groups}")
    return dict(event=event, lost=lost, counts=dict(groups), samples=sum(groups.values()),
                functions=sorted(symbols.items(), key=lambda r: (-r[1], r[0])))


def check(row):
    counts = row["counts"]
    if (row["event"] != "cpu-clock:u" or row["lost"] != 0 or row["pch"] is not False
            or row["options"] != list(MODES[row["mode"]]) or not 1 <= row["rounds"] <= 40
            or set(counts) - {"cc1plus", "library", "assembler", "other"}
            or counts["cc1plus"] < 100 or sum(counts.values()) != row["samples"]
            or sum(n for _, n in row["functions"]) != counts["cc1plus"]
            or len(dict(row["functions"])) != len(row["functions"])
            or any(not isinstance(name, str) or "/" in name or type(n) is not int or n < 1
                   for name, n in row["functions"])
            or any(not re.fullmatch("[a-f0-9]{64}", row[k]) for k in ("program", "source"))):
        raise ValueError("Invalid CPU profile")
    print(row["arch"], row["mode"], row["rounds"], row["samples"], counts, file=sys.stderr)
    for name, n in row["functions"][:14]:
        print(f"{100*n/row['samples']:5.2f}  {n:5d}  {name[:86]}", file=sys.stderr)


if __name__ == "__main__":
    parser = ArgumentParser()
    commands = parser.add_subparsers(required=True, dest="verb")
    run = commands.add_parser("compile")
    run.add_argument("mode", choices=MODES)
    run.add_argument("--rounds", type=int, choices=range(1, 41), default=6)
    run.add_argument("--front", default="r031/bolt/final")
    report = commands.add_parser("report")
    report.add_argument("metadata", type=Path)
    verify = commands.add_parser("check")
    verify.add_argument("profile", type=Path)
    args = parser.parse_args()
    if args.verb == "compile":
        compile_sample(args)
    elif args.verb == "report":
        row = json.loads(args.metadata.read_text())
        row.update(parse(sys.stdin))
        check(row)
        print(json.dumps(row, ensure_ascii=False, separators=(",", ":")))
    else:
        check(json.loads(args.profile.read_text()))
