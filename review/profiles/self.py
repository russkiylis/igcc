#!/usr/bin/env python3
"""Sample the lab's own cc1plus with an explicit plugin. Keep counts, never raw program counters."""
from argparse import ArgumentParser
from bisect import bisect_right
from collections import Counter
from pathlib import Path
import json
import os
import platform
import re
import subprocess as sp
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"gc"))
from audit import channel, select, sha, ENV, MODES


def symbols(program):
    with program.open("rb") as f:
        header = f.read(20)
    if header[:6] != b"\x7fELF\x02\x01" or header[16:18] != b"\x02\x00":
        raise ValueError("requires a non-PIE 64-bit laboratory ELF")
    result = sp.check_output(["nm", "--defined-only", "-n", "-S", "-C", program], text=True)
    names = {}
    for line in result.splitlines():
        fields = line.split(None, 3)
        if len(fields) == 4 and fields[2] in ("t", "T", "W", "w", "i"):
            base, size = (int(t, 16) for t in fields[:2])
            if size:
                name = re.sub(r"\s*\[clone \.llvm\.\d+\]$|\.llvm\.\d+$", "", fields[-1])
                if "/" in name:
                    name = "[other]"
                names[base] = (base+size, name)
    if len(names) < 1000:
        raise ValueError("use the unstripped compiler")
    starts = sorted(names)

    def resolve(pc):
        idx = bisect_right(starts, pc)-1
        if idx >= 0:
            end, name = names[starts[idx]]
            if pc < end:
                return name
        return "[outside]"
    return resolve


def parse(text, resolve):
    head, *data = text.splitlines()
    marker, cpu, n = head.split()
    if marker != "igcc-self" or len(data) != int(n) or not 100 <= int(n) < 65536:
        raise ValueError("empty or incomplete profile: "+head[:110])
    hist = Counter(resolve(int(hex_pc, 16)) for hex_pc in data)
    return dict(cpu_ns=int(cpu), n=len(data), counts=hist)


def check(doc):
    if doc["arch"] not in ("aarch64", "x86_64") or doc["plugin"] != sha(HERE/"self.cc"):
        raise ValueError("architecture or plugin source")
    if not doc["units"] or doc["pch"] is not False or doc["interval_ns"] != 1000000:
        raise ValueError("missing profile or incorrect clock")
    for unit in doc["units"]:
        if len(unit["runs"]) != doc["rounds"] or not doc["rounds"]:
            raise ValueError("rounds")
        total = Counter()
        for run in unit["runs"]:
            c = run["counts"]
            if (not 100 <= run["n"] < 65536 or sum(c.values()) != run["n"]
                    or any("/" in name or type(n) is not int or n <= 0 for name, n in c.items())
                    or not 0.18 <= run["n"]*doc["interval_ns"]/run["cpu_ns"] <= 1.1
                    or c.get("[outside]", 0) > run["n"]*0.4):
                raise ValueError("invalid sample quality")
            total.update(c)
        print(unit["name"], unit["mode"], total.total(), "samples, runs",
              [(r["n"], round(r["cpu_ns"]/1e6)) for r in unit["runs"]], flush=True)
        for name, n in total.most_common(14):
            print(f"{n/total.total():6.2%} {name[:90]}")


def build_plugin(work, tmp):
    plugin = tmp/"self.so"
    src = work/"src"
    inc = [work/"build/gcc", src/"gcc", src/"include", src/"libcpp/include", src/"libcody",
           src/"libdecnumber", src/"libdecnumber/bid", work/"build/libdecnumber"]
    sp.run(["g++-14", "-std=gnu++17", "-O2", "-shared", "-fPIC", "-fno-rtti", "-fno-exceptions",
            *["-I"+str(p) for p in inc], HERE/"self.cc", "-o", plugin, "-lrt"], check=True, cwd=tmp)
    return plugin


def sample(args, tmp):
    top = args.top.resolve(strict=True)
    work = args.work.resolve(strict=True)
    directory = top/"frontends"/args.label
    program = (directory/"cc1plus").resolve(strict=True)
    resolve = symbols(program)
    plugin = build_plugin(work, tmp)
    data = dict(arch=platform.machine(), kernel=platform.release(), program=sha(program), pch=False,
                plugin=sha(HERE/"self.cc"), rounds=args.rounds, interval_ns=1000000, units=[])
    env = ENV | dict(COMPILER_PATH=str(directory), TMPDIR=str(tmp), HOME=str(tmp))
    selected = sp.check_output(["g++-14", "-print-prog-name=cc1plus"], env=env, text=True).strip()
    if not program.samefile(selected):
        raise ValueError("bad compiler")
    cases = args.case or ["channel"]
    inputs = [channel(top,tmp)]
    if set(cases)-{"channel"}:
        inputs.extend(select(top,tmp,qt=True,cases=["project"]))
    if set(cases) - {u.name for u in inputs}:
        raise ValueError("unknown source")
    for unit in inputs:
        if unit.name not in cases:
            continue
        for mode in args.mode or ["debug"]:
            row = dict(name=unit.name, mode=mode, source=sha(unit.source), runs=[])
            data["units"].append(row)
            cmd = ["g++-14", *unit.flags, *MODES[mode], "-frandom-seed=igcc", str(unit.source)]
            if mode != "syntax":
                cmd.extend(["-o", "unit.o"])
            for _ in range(args.rounds):
                p = sp.run([*cmd, "-fplugin="+str(plugin)], env=env, cwd=tmp, text=True, capture_output=True,
                           timeout=240)
                if p.returncode or p.stdout or not p.stderr.startswith("igcc-self "):
                    raise ValueError("sampler failed: "+p.stderr[:700])
                row["runs"].append(parse(p.stderr, resolve))
            print(unit.name, mode, "complete", flush=True)
    return data


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("path", type=Path)
    p.add_argument("--work", type=Path)
    p.add_argument("--top", type=Path, default=Path.cwd())
    p.add_argument("--label", default="base")
    p.add_argument("--case", action="append")
    p.add_argument("--mode", action="append", choices=MODES)
    p.add_argument("--rounds", type=int, choices=range(1, 33), default=6)
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    if args.check:
        return check(json.loads(args.path.read_text()))
    if os.geteuid() == 0:
        raise ValueError("run as ordinary user")
    with tempfile.TemporaryDirectory(prefix="igcc-sample-") as tmp:
        data = sample(args, Path(tmp))
    check(data)
    args.path.write_text(json.dumps(data, separators=(",", ":"))+"\n")


if __name__ == "__main__":
    main()
