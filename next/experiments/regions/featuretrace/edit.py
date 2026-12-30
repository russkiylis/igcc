#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Serial A to B, then B to A. Keep only the immediately preceding generation."""
from contextlib import chdir
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns as clock

from check import HERE, TRACE, Entry, check, digest, gate, need, parse, record, save, store
from measure import trial

KEY = b"QT_FEATURE_permissions"
ASM, DEP = Path("file.s"), Path("file.d")
TRACE_FILES = (Path("events"), Path("search"), TRACE)


def build(tool, src, instrument):
    env = dict(tool.env, TMPDIR=str(Path.cwd()))
    if instrument:
        env.update(IGCC_EXPERIMENT_REGIONS="events", IGCC_EXPERIMENT_SEARCH="search",
                   IGCC_EXPERIMENT_FEATURES=str(TRACE))
        for p in TRACE_FILES:
            p.unlink(missing_ok=True)
    exe = tool.trial if instrument else tool.ref
    run = subprocess.run([exe, *tool.flags, "-MD", DEP, "-MT", "file.o", src, "-o", ASM],
                         capture_output=True, env=env, timeout=180)
    need(run.returncode == 0 and not run.stdout and not run.stderr, "compiler error or diagnostic")


def outputs():
    product = store.read(ASM, 512 << 20)[0]
    deps = store.read(DEP)[0]
    need(product and deps, "missing output")
    return product, deps


def sign(pair):
    return [digest(b) for b in pair]


def store_trace(tool, src, header, bank):
    product, dep = outputs()
    regions, search, features = (store.read(p)[0] for p in TRACE_FILES)
    base = (0, b"", product, dep, regions, search, parse(features))
    entry = record(tool, src, header, KEY, base)
    key = gate.action(tool, src, header, KEY)
    pins = []
    if isinstance(entry, Entry):
        for n, data in enumerate((product, dep)):
            path = bank / (key + "." + str(n))
            with path.open("xb") as f:
                f.write(data)
            pins.append((path, digest(data)))
    return key, (entry, pins)


def seed(tool, sources, header, bank):
    bank.mkdir(mode=0o700)
    index, rows = {}, {}
    for src in sources:
        ASM.unlink(missing_ok=True)
        DEP.unlink(missing_ok=True)
        start = clock()
        build(tool, src, True)
        compiled = clock()
        key, slot = store_trace(tool, src, header, bank)
        index[key] = slot
        end = clock()
        product = outputs()
        ASM.unlink()
        DEP.unlink()
        # The warm-up control is entirely outside the seed and edit timers.
        build(tool, src, False)
        need(outputs() == product, "baseline disagreement")
        entry = slot[0]
        eligible = isinstance(entry, Entry)
        need(eligible == (src.name != "imagecontainer.cpp"), "unexpected admission")
        need(eligible or entry == "visit-count", "unexpected refusal")
        rows[src.name] = dict(compile_ns=compiled-start, store_ns=end-compiled,
                              admitted=eligible, before=sign(product))
    return index, rows


def restore(pins):
    need(len(pins) == 2, "missing cache files")
    for path, (saved, checksum) in zip((ASM, DEP), pins):
        data = store.read(saved, 512 << 20)[0]
        need(digest(data) == checksum, "stored output changed")
        path.write_bytes(data)


def candidate(tool, src, header, index, bank):
    start = clock()
    key = gate.action(tool, src, header, KEY)
    entry, pins = index[key]
    decision = check(tool, src, header, KEY, entry)
    lookup = clock()
    if decision == "candidate":
        restore(pins)
        end = clock()
        return dict(decision=decision, lookup_ns=lookup-start, restore_ns=end-lookup,
                    rebuild_ns=0, store_ns=0, total_ns=end-start)
    # A miss includes the fresh compiler, trace checks and replacement of its entry.
    build(tool, src, True)
    compiled = clock()
    key, slot = store_trace(tool, src, header, bank)
    index[key] = slot
    end = clock()
    return dict(decision=decision, lookup_ns=lookup-start, restore_ns=0,
                rebuild_ns=compiled-lookup, store_ns=end-compiled, total_ns=end-start)


def measure(tool, sources, header, bank, reverse):
    index, rows = seed(tool, sources, header, bank)
    before = header.read_bytes()
    after = gate.switch(before, KEY)
    header.write_bytes(after)
    order = ["trial", "base"] if reverse else ["base", "trial"]
    saved = {}
    replacement = bank / "replacement"
    replacement.mkdir(mode=0o700)
    for mode in order:
        for src in sources:
            ASM.unlink(missing_ok=True)
            DEP.unlink(missing_ok=True)
            row = rows[src.name]
            if mode == "base":
                start = clock()
                build(tool, src, False)
                row["base_ns"] = clock()-start
            else:
                row["trial"] = candidate(tool, src, header, index, replacement)
            # Retrieval, the independent byte comparison and report hashes are untimed.
            current = outputs()
            if mode == order[0]:
                saved[src.name] = current
            else:
                need(saved[src.name] == current, "stale assembly or dependency output")
            row[mode+"_result"] = sign(current)
    for row in rows.values():
        changed = row["before"][0] != row["base_result"][0]
        need(changed == (not row["admitted"]) and row["before"][1] == row["base_result"][1],
             "unexpected impact")
        need(row["trial"]["decision"] == ("candidate" if row["admitted"] else "visit-count"),
             "unexpected decision")
    totals = {n: sum(row["trial"][n] for row in rows.values()) for n in
              ("lookup_ns", "restore_ns", "rebuild_ns", "store_ns", "total_ns")}
    totals["base_ns"] = sum(row["base_ns"] for row in rows.values())
    print(order, {k: round(v/1e9, 6) for k, v in totals.items()}, flush=True)
    return dict(order=order, sources=[p.name for p in sources], rows=rows, totals=totals,
                header=[digest(before), digest(after)])


def run(ref, traced, root, creator, out):
    tool = trial.Tool(ref, traced, root, None, True)
    evidence = json.loads((HERE/"real.json").read_bytes())
    need(tool.identities == evidence["images"] and tool.identities["base"] != tool.identities["trace"],
         "compiler identity")
    real = root / "usr/include" / trial.TRIPLE / "qt6"
    with TemporaryDirectory(dir=traced.parent) as tmp, chdir(tmp):
        qt = Path.cwd() / "qt6"
        shutil.copytree(real, qt, symlinks=True)
        header = qt / "QtCore/qtcore-config.h"
        need(header.resolve() == header and header.stat().st_nlink == 1, "copy only")
        initial = header.read_bytes()
        need(digest(initial) == evidence["results"]["header"], "configuration")
        tool.flags = [s.replace(str(real), str(qt)).replace("../src/", str(creator)+"/")
                      for s in tool.flags]
        need(gate.options(tool.flags), "command family")
        sources = [creator / name for name in trial.FILES]
        for src in sources:
            unit = evidence["results"]["units"][src.name]
            decision = unit["edits"]["permissions"]
            need(digest(src.read_bytes()) == unit["source"] and
                 decision["equivalent"] == (decision["decision"] == "candidate"),
                 "prior independent check")
        first = measure(tool, sources, header, Path("old-a"), False)
        second = measure(tool, sources[::-1], header, Path("old-b"), True)
        need(header.read_bytes() == initial, "failed to restore the private copy")
        for src in sources:
            a, b = first["rows"][src.name], second["rows"][src.name]
            need(a["before"] == b["base_result"] and b["before"] == a["base_result"],
                 "independent passes disagree")
    save(out, tool, "edit.py", dict(switch="permissions", passes=[first, second],
                                   evidence=digest((HERE/"real.json").read_bytes())))


if __name__ == "__main__":
    *paths, out = map(Path, sys.argv[1:])
    need(not out.exists(), "new report")
    run(*(p.resolve(strict=True) for p in paths), out)
