#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run after trial.py on Debian using a NEW work directory and output file.

python3 -B linked.py CONTROL TRIAL QMLCOMM NEW_FOLDER NEW_RESULT --direct
Use the same two g++ drivers and optional --private Qt package as trial.py.
All timings are serial wall nanoseconds. The primary sum includes rebuilding
the changed objects, making the full archive and linking. Exclude execution,
the one-time test main and the independent validation from that sum.
"""
from argparse import ArgumentParser
from contextlib import chdir
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from time import monotonic_ns as clock

import trial
from store import canonical, digest, need, read, private

MAIN = br'''#include "changestatecommand.h"
#include "debugoutputcommand.h"
#include "instancecontainer.h"
#include "imagecontainer.h"
#include <cstdio>

int main()
{
    using namespace QmlDesigner;
    const ChangeStateCommand state(41);
    const DebugOutputCommand log(QStringLiteral("audit"), DebugOutputCommand::WarningType, {11, 17});
    const InstanceContainer instance;
    const ImageContainer image(23, QImage(), 29);
    std::printf("%d %d %d %d %d\n", int(state.stateInstanceId()), int(log.type()),
                int(instance.instanceId()), int(image.instanceId()), int(image.keyNumber()));
}
'''
SECTIONS = ("-ffunction-sections", "-fdata-sections")
AR = "/usr/bin/ar"
NM = "/usr/bin/nm"
ARCHIVE = "libfour.a"
MEMBERS = ("state.o", "debug.o", "instance.o", "image.o")
METHODS = ("ChangeStateCommand::stateInstanceId", "DebugOutputCommand::type",
           "InstanceContainer::instanceId", "ImageContainer::instanceId", "ImageContainer::keyNumber")
LINK = ("-fuse-ld=bfd", "-Wl,--gc-sections,-Map=probe.map", "main.o", ARCHIVE,
        "-lQt6Gui", "-lQt6Core", "-o", "probe")
SIDES = ("base", "candidate")
ALL = tuple(range(4))


def plans():
    """The last three transitions touch only changestatecommand.cpp."""
    for i, value in enumerate(trial.VALUES):
        if i == 0:
            decisions = ("miss",) * 4
        elif i == len(trial.VALUES) - 1:
            decisions = ("exact",) * 4
        else:
            decisions = ("miss",) + ("skipped",) * 3
        yield value, 0, ALL, decisions
    for edit, decision in ((3, "miss"), (5, "miss"), (3, "exact")):
        yield trial.VALUES[-1], edit, (0,), (decision,)


def expected(value, edit):
    return f"{41 + value + edit} 1 -1 23 29\n".encode()


def command(env, args, stdout=b""):
    begin = clock()
    p = subprocess.run(args, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=300)
    elapsed = clock() - begin
    need(p.returncode == 0 and not p.stderr and (stdout is None or p.stdout == stdout),
         (args[0], p.returncode, p.stderr[:640], p.stdout[:120]))
    return elapsed, p.stdout


def extracted(link_map, symbols):
    names = set(re.findall(rb"libfour\.a\(([^()\n]+)\)", link_map))
    need(names == {m.encode() for m in MEMBERS}, "unexpected archive extraction")
    for method in METHODS:
        name = ("QmlDesigner::" + method + "() const").encode()
        need(any(line.endswith(b" T " + name) or line.endswith(b" t " + name)
                 for line in symbols.splitlines()), "missing method " + method)
    return sorted(s.decode() for s in names)


def setup(tool):
    tool.flags.extend(SECTIONS)
    Path("main.cc").write_bytes(MAIN)
    elapsed, _ = command(tool.env, [tool.ref, *tool.flags, "-c", "main.cc", "-o", "main.o"])
    return dict(ns=elapsed, source=digest(MAIN), output=digest(read(Path("main.o"))[0]))


def compile_units(tool, side, changed, bank):
    # The original Tool measures process time for controls and the complete
    # lookup path for candidates. Also use a symmetric outer timer on both.
    units = []
    for i, member in enumerate(MEMBERS):
        if i not in changed:
            Path(member).write_bytes(bank[i][0])
            continue
        begin = clock()
        if side == "base":
            elapsed, obj, dep, _ = tool.compile(i, True)
            row = dict(ns=elapsed, pre=0, full=elapsed, decision="fresh")
        else:
            row, obj, dep = tool.candidate(i)
        tool.output.replace(member)
        ns = clock() - begin
        need(read(Path(member), 512 << 20)[0] == obj and read(Path("file.d"))[0] == dep,
             "compiler output or depfile not restored")
        bank[i] = (obj, dep)
        units.append(dict(row, index=i, wall=ns, obj=digest(obj), deps=digest(dep)))
    return units


def build(tool, side, bank, changed, answer):
    units = compile_units(tool, side, changed, bank)
    for name in (ARCHIVE, "probe", "probe.map"):
        Path(name).unlink(missing_ok=True)
    archive_ns, _ = command(tool.env, [AR, "rcsD", ARCHIVE, *MEMBERS])
    link_ns, _ = command(tool.env, [tool.ref, *LINK])
    # Validation and execution do not contribute to the primary build time.
    command(tool.env, [AR, "t", ARCHIVE], ("\n".join(MEMBERS) + "\n").encode())
    _, syms = command(tool.env, [NM, "-C", "--defined-only", "probe"], stdout=None)
    used = extracted(read(Path("probe.map"))[0], syms)
    archive, binary = (read(Path(n), 512 << 20)[0] for n in (ARCHIVE, "probe"))
    need(archive.startswith(b"!<arch>\n") and binary.startswith(b"\x7fELF"), "unexpected build products")
    run_ns, stdout = command(tool.env, ["./probe"], answer)
    compile_ns = sum(u["wall"] for u in units)
    times = dict(compile=compile_ns, archive=archive_ns, link=link_ns, run=run_ns,
                 primary=compile_ns + archive_ns + link_ns)
    result = dict(units=units, ns=times, extracted=used, archive=digest(archive),
                  binary=digest(binary), stdout=stdout.decode().strip(), diagnostics=digest(b""))
    return result, (archive, binary, stdout)


def validate(rows):
    schedule = list(plans())
    need(len(rows) == len(schedule), "incomplete build sequence")
    for idx, (row, (value, edit, changed, decisions)) in enumerate(zip(rows, schedule, strict=True)):
        need((row["value"], row["edit"]) == (value, edit) and
             row["first"] == SIDES[idx % 2], "wrong edit sequence or order")
        for side in SIDES:
            r = row[side]
            times = r["ns"]
            need(all(type(v) is int and v > 0 for v in times.values()) and
                 times["compile"] == sum(u["wall"] for u in r["units"]) and
                 times["primary"] == times["compile"] + times["archive"] + times["link"],
                 "wrong primary time")
            need(tuple(u["index"] for u in r["units"]) == changed and
                 tuple(u["decision"] for u in r["units"]) ==
                 (decisions if side == "candidate" else ("fresh",) * len(changed)), "wrong rebuild")
            need(all(u["wall"] >= u["ns"] > 0 and (u["full"] > 0) ==
                     (u["decision"] in ("fresh", "miss")) for u in r["units"]), "wrong compile time")
            need(r["stdout"] == expected(value, edit).decode().strip() and
                 r["diagnostics"] == digest(b"") and r["extracted"] == sorted(MEMBERS), "wrong run")
        for key in ("archive", "binary", "stdout", "diagnostics", "extracted"):
            need(row["base"][key] == row["candidate"][key], "mismatched " + key)
        for a, b in zip(row["base"]["units"], row["candidate"]["units"], strict=True):
            need((a["obj"], a["deps"]) == (b["obj"], b["deps"]), "unit mismatch")
    for key in ("archive", "binary"):
        values = [r["base"][key] for r in rows]
        need(len(set(values)) == 6 and values[0] == values[4] and values[5] == values[7],
             "non-repeatable product")
    for i in ALL:
        objs = [r["base"]["units"][i]["obj"] for r in rows[:len(trial.VALUES)]]
        need(len(set(objs)) == (4 if i == 0 else 1) and objs[0] == objs[-1], "header effect")


def run(tool, source):
    need(not tool.cross and len(trial.FILES) == len(MEMBERS), "native four-unit trial only")
    private(Path.cwd())
    main = setup(tool)
    target = Path("../src") / trial.FILES[0]
    need(source.count(b" + amount;") == 1, "unexpected source")
    banks = {side: {} for side in SIDES}
    rows = []
    for index, (value, edit, changed, _) in enumerate(plans()):
        if edit:
            target.write_bytes(source.replace(b" + amount;", f" + amount + {edit};".encode()))
        else:
            tool.source.write_bytes(trial.configuration(value))
        order = SIDES[::-1] if index % 2 else SIDES
        row = dict(value=value, edit=edit, first=order[0], source=digest(read(target)[0]))
        products = {}
        for side in order:
            row[side], products[side] = build(tool, side, banks[side], changed, expected(value, edit))
        need(banks["base"] == banks["candidate"], "different object or dependency bytes")
        need(products["base"] == products["candidate"], "different archive, executable or stdout bytes")
        rows.append(row)
        print(value, edit, row["base"]["stdout"], "ms compile / archive / link / primary", *(
            side + " " + " ".join(f'{row[side]["ns"][k]/1e6:.2f}' for k in
                                  ("compile", "archive", "link", "primary")) for side in SIDES), flush=True)
    validate(rows)
    scripts = {n: digest((trial.HERE / n).read_bytes()) for n in
               ("linked.py", "trial.py", "store.py", "direct.py", "generate.py", "regions.inc", "lookups.inc")}
    return dict(schema=1, direct=tool.fast, images=tool.identities, main=main, scripts=scripts,
                flags=digest(canonical(tool.flags)), link=LINK, ar=digest(read(Path(AR).resolve())[0]),
                rows=rows)


def main():
    p = ArgumentParser(description=__doc__)
    for key in ("control", "trial", "source", "folder", "result"):
        p.add_argument(key, type=Path)
    p.add_argument("--direct", action="store_true")
    p.add_argument("--private", type=Path)
    opt = p.parse_args()
    need(sys.platform == "linux" and os.geteuid() != 0, "run as a regular Debian user")
    need(not opt.folder.is_symlink() and not opt.result.is_symlink() and not opt.result.exists(), "new paths")
    ref, driver, src, root, out = (x.resolve() for x in
                                   (opt.control, opt.trial, opt.source, opt.folder, opt.result))
    extra = opt.private.resolve() if opt.private else None
    modified = trial.prepare(src, root)
    with chdir(root / "build"):
        report = run(trial.Tool(ref, driver, None, extra, opt.direct), modified)
    with out.open("xb") as f:
        f.write(canonical(report) + b"\n")


if __name__ == "__main__":
    main()
