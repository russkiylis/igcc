#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare twelve actual rebuilds of a source with no qualifying sibling group."""
from argparse import ArgumentParser
import gzip
import json
import os
from pathlib import Path
import shlex
import shutil
from statistics import median
from tempfile import TemporaryDirectory

import focus
from focus import HERE, routes
import edits
from projects import CXX, LAUNCH, configure, digest, extract, outputs, prefixes, qml, query, require

OLD = b"Print this help text"
MESSAGES = (
    "Display usage",
    "List all available operations",
    "Show the command summary",
    "Describe supported operations",
    "Print help and exit",
    "List commands for this SDK",
    "Show the list of options",
    "Print usage and arguments",
    "Show available SDK operations",
    "Print a brief description",
    "Show commands and options",
    "Display the complete help text",
)


def variants(original):
    need = focus.boundary(original)
    require(need == 922 and original.count(OLD) == 1 and OLD not in original[:need], "wrong main file")
    return [original.replace(OLD, s.encode()) for s in MESSAGES]


def verify_change(previous, app, target):
    require(previous["archives"] == app["archives"] and previous["help"] != app["help"]
            and previous["binary"] != app["binary"], "bad link or stale help")
    old = previous["objects"]
    require(old.keys() == app["objects"].keys(), "changed object list")
    changed = []
    for name, item in app["objects"].items():
        require(old[name]["count"] == item["count"] and old[name]["deps"] == item["deps"], "changed headers")
        if old[name]["obj"] != item["obj"]:
            changed.append(name)
    require(changed == [target], ("wrong object delta", changed))


def run(root, args):
    qml.ENV.update(QT_HASH_SEED="0", LC_ALL="C.UTF-8")
    src = extract(root, args.input)
    main = src/"main.cpp"
    original = main.read_bytes()
    versions = variants(original)
    folder = root/"build"
    tools = dict(default=CXX, live=CXX, checked=CXX)
    if args.mode == "balanced":
        tools["plain"] = qml.baseline(root, args.plain)
    doc = dict(format=1, jobs=2, mode=args.mode, profile=args.profile, source=prefixes.ARCHIVE_SHA, original=digest(original),
               edits=[digest(s) for s in versions], client=digest(LAUNCH.read_bytes()),
               scripts={p:digest((HERE/p).read_bytes()) for p in ("timing_focus.py", "focus.py")},
               launcher=digest(Path(edits.__file__).read_bytes()), engine=qml.compiler(focus.ENGINE/"cxx"),
               reference=qml.compiler(CXX), products=[], runs=[])
    if "plain" in tools:
        doc["plain"] = qml.compiler(tools["plain"])

    def one(side):
        main.write_bytes(original)
        os.utime(main, (edits.EPOCH, edits.EPOCH))
        compiler = tools[side]
        _, _, targets = configure(folder, src, compiler, False)
        if args.profile == "debug":
            query(root, "cmake", "-S", src, "-B", folder, "-DCMAKE_BUILD_TYPE=Debug",
                  "-DCMAKE_CXX_FLAGS=-O0", "-DCMAKE_CXX_FLAGS_DEBUG=-g")
        target, = (k for k in targets if k.endswith("/main.cpp.o"))
        require(target == doc.setdefault("target", target), "changed target")
        rows = json.loads((folder/"compile_commands.json").read_text())
        flags = {r["output"]:shlex.split(r["command"])[1:] for r in rows}
        debug = args.profile == "debug"
        expected_debug = "-g" if debug else "-g0"
        require(len(flags) == len(targets) and sorted(flags) == targets and all(
            "-O0" in values and [f for f in values if f.startswith("-g")] == [expected_debug]
            for values in flags.values()), "unexpected debug configuration")
        key = digest(json.dumps(flags, sort_keys=True).replace(str(root), "<ROOT>").encode())
        require(key == doc.setdefault("flags", key), "changed options")
        if side in ("live", "checked"):
            groups = routes.select(rows, folder, qml.ENV, 3)
            require(len(groups) == (0 if debug else 17) and not any(t.path == main for t in groups.values()),
                    "already covered")
            selection = focus.choose(rows, folder, main)
            require(tuple(flags[target][:-4]) == selection.flags, "selected flags differ")
            query(root, "cmake", "-S", src, "-B", folder, "-DCMAKE_CXX_COMPILER_LAUNCHER="+str(LAUNCH))
        # This trial starts in an already built tree. No session is alive while
        # seeding the tree. The first edit pays for controller and parser setup.
        query(folder, "cmake", "--build", folder, "--parallel", "2")
        before = outputs(folder, targets)
        require(before == doc.setdefault("initial", before), "different initial products")
        binary, = (p for p in folder.rglob("sdktool") if p.is_file() and os.access(p, os.X_OK))
        def debug_sections():
            output = query(folder, "readelf", "--wide", "--section-headers", target)
            require((".debug_info " in output) == debug and (".debug_line " in output) == debug,
                    "wrong debug sections")
            return digest(output.encode())

        initial_sections = debug_sections()
        require(doc.setdefault("initial_sections", initial_sections) == initial_sections, "different section table")

        def portable_help():
            return query(folder, binary, "--help").replace(str(root), "<ROOT>")

        initial_help = digest(portable_help().encode())
        require(doc.setdefault("initial_help", initial_help) == initial_help, "different original help")
        log = folder/".ninja_log"
        prev = log.read_bytes()
        record = dict(side=side, steps=[], close_ns=0)
        command = ["/usr/bin/python3", "-I", "-B", HERE/"focus.py", folder, "--file", main]
        with edits.builder(root, folder, side, record, interactive_command=command) as step:
            for i, version in enumerate(versions):
                main.write_bytes(version)
                elapsed = step()
                now = log.read_bytes()
                ninja = edits.intervals(edits.recent(prev, now), "sdktool")
                prev = now
                require(ninja["edges"]["compile"] == 1, "unexpected rebuild")
                app = outputs(folder, targets)
                help_text = portable_help()
                require(MESSAGES[i] in help_text and OLD.decode() not in help_text, "stale executable")
                verify_change(before, app, target)
                if not doc["runs"]:
                    doc["products"].append(app)
                else:
                    require(doc["products"][i] == app, ("different products", side, i))
                before = app
                record["steps"].append(dict(ns=elapsed, products=edits.fingerprint(app), ninja=ninja,
                                            help=digest(help_text.encode()), sections=debug_sections()))
        if "report" in record:
            steps = record["report"]["steps"]
            require(len(steps) == len(versions), "missing edit")
            for i, s in enumerate(steps):
                require(s["served"] == s["launched"] == 1 and s["reused"] == int(i != 0)
                        and s["verified"] == int(side == "checked")
                        and s["events"][0]["object"] == doc["products"][i]["objects"][target]["obj"],
                        ("session coverage", i, s["results"]))
        doc["runs"].append(record)
        print(side, "first, next eleven, total", *[round(x/1e9, 3) for x in totals(record)], flush=True)
        shutil.rmtree(folder)

    orders = {"balanced": edits.ORDERS, "pilot": [["live"]], "pair": [["live", "default"]],
              "checked": [["checked"]]}[args.mode]
    for order in orders:
        for variant in order:
            one(variant)
    return doc


def totals(record):
    first = record["steps"][0]["ns"]
    rest = sum(s["ns"] for s in record["steps"][1:])
    return first, rest, first+rest+record["close_ns"]


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("input", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--plain", type=Path)
    cli.add_argument("--profile", choices=("lean", "debug"), default="lean")
    cli.add_argument("--mode", choices=("pilot", "pair", "checked", "balanced"), default="pilot")
    args = cli.parse_args()
    require(not args.output.exists() and (args.plain or args.mode != "balanced"), "bad output or missing baseline")
    with TemporaryDirectory() as tmp:
        doc = run(Path(tmp).resolve(), args)
    with args.output.open("xb") as out:
        out.write(gzip.compress((json.dumps(doc, sort_keys=True, separators=(",", ":"))+"\n").encode(), mtime=0))
    for side in edits.SIDES:
        series = [totals(row) for row in doc["runs"] if row["side"] == side]
        if series:
            print(side, "medians in seconds", [round(median(values)/1e9, 4) for values in zip(*series)])
