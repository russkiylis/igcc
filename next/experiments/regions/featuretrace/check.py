#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Single frontend trace. A candidate is never returned to a build."""
from collections import defaultdict
from copy import copy
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "features"))
import gate
from measure import digest, direct, invoke, need, store
from strict import outcome

FEATURE = re.compile(rb"([dunx]) ([0-9]{1,20}) ([0-9]{1,20}) (QT_FEATURE_[a-zA-Z0-9_]{1,200})")
TRACE = Path("features.log")


def parse(data):
    lines = data.split(b"\n")
    need(3 < len(lines) < 50000 and lines[0] == b"features 1" and not lines[-1]
         and lines[-2] == b"end %d" % (len(lines)-3), "incomplete feature log")
    result = defaultdict(list)
    for line in lines[1:-2]:
        m = FEATURE.fullmatch(line)
        need(m, "unsupported event")
        result[m[4]].append((m[1].decode(), (int(m[2]), int(m[3]))))
    return dict(result)


def events(stream, key):
    return "".join(k for k, origin in stream.get(key, ()))


def history(stream, key, target):
    items = stream.get(key, ())
    if len(items) == 1 and items[0] == ("d", target) and target[1] != 0:
        return None
    if any(k in ("n", "u") for k, origin in items):
        return "observed"
    return "definition-history"


def pair(tool, src):
    plain = invoke(tool, tool.ref, src)
    trial = copy(tool)
    trial.env = dict(tool.env, IGCC_EXPERIMENT_FEATURES=str(TRACE))
    TRACE.unlink(missing_ok=True)
    traced = invoke(trial, trial.trial, src, trace=True)
    need(plain == traced, "compiler disagreement")
    regions = Path("events").read_bytes()
    search = Path("search").read_bytes()
    store.parse(regions)
    direct.queries(search)
    features = parse(TRACE.read_bytes())
    return (*traced, regions, search, features)


@dataclass
class Entry:
    action: str
    successor: bytes
    names: list
    dep: bytes
    fingerprint: str


def supported(src, header):
    return header.name == "qtcore-config.h" and not header.is_symlink() and not src.is_symlink()


def record(tool, src, header, key, base):
    try:
        if not gate.options(tool.flags):
            return "options"
        if not supported(src, header):
            return "input"
        rc, err, asm, dep, regions, search, features = base
        if rc or err or not asm or not dep:
            return "baseline"
        names = direct.queries(search)
        data, stamp, target = direct.inspect(names, dep, header)
        store.parse(regions)
        prefix = b"f %d %d " % target
        if [x for x in regions.splitlines() if x.startswith(prefix)] != [prefix + str(len(data)).encode()]:
            return "visit-count"
        successor = gate.switch(data, key)
        if not successor:
            return "header"
        return history(features, key, target) or Entry(
            gate.action(tool, src, header, key), successor, names, dep, stamp)
    except (ValueError, OSError):
        return "invalid-input"


def check(tool, src, header, key, entry):
    try:
        if isinstance(entry, str):
            return entry
        if not supported(src, header):
            return "input"
        if not gate.options(tool.flags) or gate.action(tool, src, header, key) != entry.action:
            return "action"
        data, stamp, _ = direct.inspect(entry.names, entry.dep, header)
        if data != entry.successor:
            return "edit"
        if stamp != entry.fingerprint:
            return "inputs"
        return "candidate"
    except (ValueError, OSError):
        return "invalid-input"


def checked(tool, src, header, key, entry, base):
    # The decision is complete before the fresh compilers run.
    decision = check(tool, src, header, key, entry)
    fresh = pair(tool, src)
    row = outcome(decision, base, fresh)
    need(decision != "candidate" or row["equivalent"], "false acceptance")
    return dict(before=events(base[6], key), after=events(fresh[6], key), **row)


def save(out, tool, name, results):
    scripts = {p: digest((HERE / p).read_bytes())
               for p in ("check.py", "generate.py", "feature.inc", name)}
    report = dict(format=1, images=tool.identities, scripts=scripts,
                  gate=digest((HERE.parent/"features/gate.py").read_bytes()), results=results)
    with out.open("x") as f:
        json.dump(report, f, indent=2, sort_keys=True)
        f.write("\n")
