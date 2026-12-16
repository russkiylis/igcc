#!/usr/bin/env python3
"""Validate the optional qsb -O step separately. Leave original build products intact."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def commands(build):
    marker = build / "qtbase/bin/qsb"
    proc = subprocess.Popen(["ninja", "-t", "commands", "all"], cwd=build,
                            stdout=subprocess.PIPE, text=True)
    rows = []
    with proc:
        for line in proc.stdout:
            if "bin/qsb " not in line or " -O " not in line:
                continue
            cd, qsb, _ = line.split(" && ", 2)
            change, folder = shlex.split(cd)
            cmd = shlex.split(qsb)
            if change != "cd" or cmd[0] != str(marker) or not Path(folder).is_relative_to(build):
                raise ValueError(cd)
            output = Path(cmd[cmd.index("-o") + 1])
            if not output.resolve().is_relative_to(build) or not output.is_file():
                raise ValueError(output)
            if not Path(cmd[-1]).resolve().is_relative_to(build.parent):
                raise ValueError(cmd[-1])
            rows.append((build, folder, output, cmd))
    if proc.returncode or not rows:
        raise ValueError(f"Ninja returned {proc.returncode}, {len(rows)} commands")
    return rows


def repeat(row):
    build, folder, old, cmd = row
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / old.name
        cmd[cmd.index("-o")+1] = str(path)
        cmd[cmd.index("--depfile")+1] = str(path) + ".d"
        if "-s" in cmd:
            cmd.remove("-s")  # qsb normally suppresses optimizer failures.
        result = subprocess.run(cmd, cwd=folder, encoding="utf8",
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        count = len(re.findall(r"(?m)^spirv-opt -O ", result.stdout))
        if result.returncode or not count or re.search(
                r"(?:Failed to run|crashed|timed out|non-zero error code|error:)", result.stdout):
            raise RuntimeError((old, result.stdout[-900:]))
        return str(old.relative_to(build)), (count, digest(old), digest(path))


def main():
    os.environ["LC_ALL"] = "C.UTF-8"
    dest = Path(sys.argv[1])
    result = {"version": subprocess.check_output(["spirv-opt", "--version"], text=True).strip()}
    for label in ("real-gcc", "real-igcc"):
        jobs = commands(Path.cwd() / label)
        with ThreadPoolExecutor(max_workers=6) as pool:
            data = dict(pool.map(repeat, jobs))
        if len(data) != len(jobs):
            raise ValueError("Duplicate shader output")
        print(label, len(data), "outputs", sum(x[0] for x in data.values()), "optimizer calls",
              sum(x[1] != x[2] for x in data.values()), "outputs changed")
        result[label] = data
    dest.write_text(json.dumps(result, sort_keys=True) + "\n")
    if result["real-gcc"] != result["real-igcc"]:
        raise ValueError("Different qsb outputs or optimizer counts")


if __name__ == "__main__":
    main()
