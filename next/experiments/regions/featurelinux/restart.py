#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Four fresh worker processes. No in-memory index survives an edit."""
from argparse import ArgumentParser
from contextlib import chdir
import json
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic_ns as clock

from native import (HEX, Test, canonical, digest, measure, need, options, prepare,
                    private, read, report, save, seed)

PHASES = ("seed-a", "edit-b", "seed-b", "edit-a")


def commit(folder, payload):
    folder.mkdir(mode=0o700)
    private(folder)
    raw = canonical(payload)
    pin = digest(raw)
    with (folder/pin).open("xb") as f:
        f.write(raw)
    # A failed or interrupted writer leaves no usable pointer.
    with (folder/"id").open("x") as f:
        f.write(pin)


def load(folder):
    private(folder)
    pin = read(folder/"id", 64)[0].decode("ascii")
    need(HEX.fullmatch(pin), "invalid generation pointer")
    raw = read(folder/pin)[0]
    need(digest(raw) == pin, "changed index")
    data = json.loads(raw)
    need(canonical(data) == raw, "invalid encoding")
    return data


def worker(a):
    os.umask(0o077)
    i = PHASES.index(a.phase)
    generation = i//2
    if i == 0:
        prepare(a)
    with chdir(a.work):
        private(Path.cwd())
        start = clock()
        test = Test(a)
        setup_ns = clock()-start
        sources = test.files[::-1] if generation else test.files
        bank = Path("bank"+str(generation))
        index = Path("index"+str(generation))
        if not i % 2:
            if generation:
                prev = load(Path("pass0"))
                need(prev["context"] == test.manifest and
                     prev["sample"]["header"][1] == digest(read(test.header)[0]),
                     "changed context before second seed")
            state = seed(test, bank, sources)
            commit(index, state)
            print(a.phase, "index persisted", flush=True)
            return
        start = clock()
        state = load(index)
        reload_ns = clock()-start
        row = measure(test, bank, state, sources, bool(generation))
        row["worker_setup_ns"] = setup_ns
        row["reload_ns"] = reload_ns
        row["including_setup_ns"] = setup_ns + reload_ns + row["totals"]["total_ns"]
        commit(Path("pass"+str(generation)), dict(context=test.manifest, sample=row))
        if generation:
            first = load(Path("pass0"))
            need(first["context"] == test.manifest, "different tools or inputs across passes")
            save(Path("report.json"), report("restart", test.manifest, [first["sample"], row]))


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--phase", choices=PHASES)
    a = options(p)
    if a.phase is not None:
        worker(a)
        return
    for phase in PHASES:
        # Deliberately pass only the command arguments. Each process reconstructs
        # its command, rechecks the toolchain and reloads the private state.
        subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()), *sys.argv[1:],
                        "--phase", phase], check=True)


if __name__ == "__main__":
    main()
