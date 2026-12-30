#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check schema 2 trial.py reports without importing or executing the trial.

Only reports with the same kind and build directory must agree byte for byte.
Use --source and --control/--trial for independent local input checks or --pin
with trusted report digests. Internal consistency alone cannot prove authenticity.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from statistics import median

HERE = Path(__file__).resolve().parent
FILES = ("commands/changestatecommand.cpp", "commands/debugoutputcommand.cpp",
         "container/instancecontainer.cpp", "container/imagecontainer.cpp")
SCRIPTS = ("probe.mk", "regions.inc", "lookups.inc", "generate.py", "store.py",
           "direct.py", "trial.py")
TOP = "schema kind direct images commands cwd scripts inputs cache_bytes entries rows edits"
STEP = "base first ns pre full decision deps output"
SHA = re.compile(r"[a-f0-9]{64}")


def need(condition, message):
    if not condition:
        raise ValueError(message)


def fields(value, names, where):
    need(type(value) is dict and set(value) == set(names), where + " fields")


def check_sha(value, where):
    need(type(value) is str and SHA.fullmatch(value), where + " SHA-256")


def digests(mapping, keys, where):
    fields(mapping, keys, where)
    for item in mapping.values():
        check_sha(item, where)


def integer(value, where, minimum=1):
    need(type(value) is int and minimum <= value < 2**63, where + " integer")


def unique(pairs):
    result = dict(pairs)
    need(len(result) == len(pairs), "duplicate JSON field")
    return result


def load(path, pin=None):
    with path.open("rb") as f:
        raw = f.read(1_048_577)
    need(len(raw) <= 1_048_576, "oversize report")
    if pin is not None:
        need(sha256(raw).hexdigest() == pin, "report digest")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique)


def file_hash(path):
    h = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def recipe(base, trial, sysroot=None, private=None):
    """Independent encoding of the expected commands. No compiler invocation."""
    triple = "x86_64-linux-gnu"
    inc = (sysroot or Path("/")) / "usr/include"
    qt = inc / triple / "qt6"
    ext = ((private / "usr/include" / triple / "qt6") if private else qt) / "QtCore/6.8.2"
    flags = "-std=gnu++20 -O0 -g -fPIC -frandom-seed=regions -Werror=date-time".split()
    flags += ["-DQT_CORE_LIB", "-DQT_GUI_LIB", "-fdiagnostics-color=never"]
    if sysroot:
        gcc = sysroot / "usr/lib/igcc/toolchains/16/lib/gcc" / triple / "16/include"
        cxx = gcc / "c++"
        flags += ["-nostdinc", "-D_GNU_SOURCE", "-quiet", "-Wno-attributes"]
        flags += ["-isystem" + str(d) for d in (cxx, cxx/triple, cxx/"backward", gcc, inc/triple, inc)]
    flags += ["-I../src/" + name for name in ("commands", "container", "types", "interfaces")]
    flags += ["-isystem" + str(d) for d in (qt, qt/"QtCore", qt/"QtGui", ext, ext/"QtCore")]
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "SOURCE_DATE_EPOCH": "1750000000"}
    result = {}
    for i, name in enumerate(FILES):
        common = flags + ["-DACTIVE_CHANNEL=" + ("0" if i else "1"), "-include", "../src/local_setting.h"]
        common += ["-MD"] + ([] if sysroot else ["-MF"]) + ["file.d", "-MT", "file.o"]
        result[name] = {}
        for role in ("base", "trial", "pre"):
            cmd = [str(base if role == "base" else trial), *common]
            cmd += ["-E"] if role == "pre" else ([] if sysroot else ["-c"])
            cmd += ["../src/" + name, "-o", "file.ii" if role == "pre" else ("file.s" if sysroot else "file.o")]
            payload = json.dumps([cmd, env], sort_keys=True, separators=(",", ":")).encode()
            result[name][role] = sha256(payload).hexdigest()
    return result


def check_step(s, direct, expected, first, where):
    fields(s, STEP.split(), where)
    need(s["decision"] == expected and s["first"] is first, where + " decision or run order")
    for key in ("base", "ns", "pre", "full"):
        integer(s[key], where + " " + key, int(key in ("base", "ns")))
    need((s["pre"] == 0) == direct and (s["full"] > 0) == (expected == "miss")
         and s["ns"] >= s["pre"] + s["full"], where + " inconsistent phase times")
    for key in ("deps", "output"):
        check_sha(s[key], where + " " + key)


def validate(d, *, source=None, images=None, commands=None):
    fields(d, TOP.split(), "report")
    integer(d["schema"], "schema")
    integer(d["entries"], "entries")
    integer(d["cache_bytes"], "cache size")
    need(d["schema"] == 2 and d["entries"] == 9 and d["cache_bytes"] >= 9 * 101,
         "wrong schema or cache inventory")
    need(type(d["direct"]) is bool and d["kind"] in ("assembly", "object"), "trial mode")
    check_sha(d["cwd"], "cwd")
    digests(d["scripts"], SCRIPTS, "trial scripts")
    need(d["scripts"] == {n: file_hash(HERE/n) for n in SCRIPTS}, "changed trial scripts")
    digests(d["inputs"], FILES, "original sources")
    need(len(set(d["inputs"].values())) == 4, "duplicate source identity")
    if source is not None:
        need(d["inputs"] == {n: file_hash(source/n) for n in FILES}, "original sources differ")
    roles = ["base", "trace"]
    if d["kind"] == "object":
        roles += ["base_cc1plus", "trace_cc1plus"]
    digests(d["images"], roles, "images")
    need(d["images"][roles[-2]] != d["images"][roles[-1]], "identical frontends")
    if images is not None:
        need(d["images"] == images, "compiler images differ")
    fields(d["commands"], FILES, "commands")
    used = set()
    for name, values in d["commands"].items():
        fields(values, ("base", "trial", "pre"), "command")
        for role, token in values.items():
            if role == "pre" and d["direct"]:
                need(token is None, "direct trial has preprocessing command")
                continue
            check_sha(token, role + " command")
            need(token not in used, "duplicate command")
            used.add(token)
            if commands is not None:
                need(token == commands[name][role], "command differs for " + name + " " + role)
    rows, edits = d["rows"], d["edits"]
    need(type(rows) is list and len(rows) == 5 and type(edits) is list and len(edits) == 3,
         "expected five header states and three body states")
    for v, row in enumerate(rows):
        need(type(row) is list and len(row) == 4, "incomplete header state")
        for i, step in enumerate(row):
            decision = "exact" if v == 4 else ("miss" if not v or not i else "skipped")
            check_step(step, d["direct"], decision, (i+v) % 2 == 0, f"header {v}/{i}")
    for i, step in enumerate(edits):
        check_step(step, d["direct"], "exact" if i == 2 else "miss", i == 1, f"body {i}")
    deps = [s["deps"] for s in rows[0]]
    need(len(set(deps)) == 4 and all([s["deps"] for s in row] == deps for row in rows)
         and all(s["deps"] == deps[0] for s in edits), "dependency identity")
    initial = [s["output"] for s in rows[0]]
    need(all([s["output"] for s in row[1:]] == initial[1:] for row in rows)
         and rows[-1][0]["output"] == initial[0] and edits[-1]["output"] == edits[0]["output"],
         "changed previously observed product")
    need(len({s["output"] for row in rows + [edits] for s in row}) == 9, "product identity")


def summary(d):
    def totals(groups):
        # Four sequential units form ONE paired header observation.
        base = [sum(s["base"] for s in group) for group in groups]
        trial = [sum(s["ns"] for s in group) for group in groups]
        return dict(samples=len(base), base_ns=median(base), trial_ns=median(trial),
                    trial_over_base=median(t/b for t, b in zip(trial, base)))

    rows, edits = d["rows"], d["edits"]
    return dict(kind=d["kind"], direct=d["direct"], steps=23, cache_bytes=d["cache_bytes"],
                header_initial=totals(rows[:1]), header_new=totals(rows[1:4]),
                header_return=totals(rows[4:]), body_new=totals([[e] for e in edits[:2]]),
                body_return=totals([edits[2:]]))


def verify(reports, **local):
    need(reports, "no reports")
    same_kind, same_dir = {}, {}
    for d in reports:
        validate(d, **local)
        need(d["inputs"] == reports[0]["inputs"], "different original sources")
        kind = d["kind"]
        commands = [[d["commands"][n][r] for r in ("base", "trial")] for n in FILES]
        signature = (d["images"], commands)
        need(same_kind.setdefault(kind, signature) == signature, "different commands or images")
        if not d["direct"]:
            need(same_kind.setdefault((kind, "pre"), d["commands"]) == d["commands"],
                 "different preprocessing commands")
        products = [(s["output"], s["deps"]) for row in d["rows"] + [d["edits"]] for s in row]
        need(same_dir.setdefault((kind, d["cwd"]), products) == products,
             "different products or dependencies in the same build directory")
    return [summary(d) for d in reports]


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("reports", nargs="*", type=Path, help="defaults to results/*.json")
    cli.add_argument("--pin", action="append", help="trusted SHA-256 per report in argument order")
    cli.add_argument("--source", type=Path, help="directory with the four original Qt Creator files")
    for name in ("control", "trial", "sysroot", "private", "control-cc1plus", "trial-cc1plus"):
        cli.add_argument("--" + name, type=Path)
    a = cli.parse_args()
    try:
        paths = a.reports or sorted((HERE/"results").glob("*.json"))
        pins = a.pin or [None] * len(paths)
        need(len(pins) == len(paths), "one --pin per report")
        options = dict(source=a.source)
        if any([a.control, a.trial, a.sysroot, a.private, a.control_cc1plus, a.trial_cc1plus]):
            need(a.control and a.trial, "--control and --trial required together")
            binaries = dict(base=a.control, trace=a.trial)
            if not a.sysroot:
                need(a.control_cc1plus and a.trial_cc1plus, "object checks require both cc1plus images")
                binaries.update(base_cc1plus=a.control_cc1plus, trace_cc1plus=a.trial_cc1plus)
            else:
                need(not (a.control_cc1plus or a.trial_cc1plus), "unexpected additional cc1plus images")
            options["images"] = {k: file_hash(p) for k, p in binaries.items()}
            options["commands"] = recipe(a.control.resolve(), a.trial.resolve(),
                                         a.sysroot and a.sysroot.resolve(), a.private and a.private.resolve())
        data = [load(path, pin) for path, pin in zip(paths, pins)]
        result = verify(data, **options)
    except (ValueError, OSError, RecursionError) as exc:
        cli.error(str(exc))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
