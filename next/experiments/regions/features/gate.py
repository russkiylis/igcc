#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Conservative research filter. A positive decision still requires a fresh compiler comparison."""
from dataclasses import dataclass
from pathlib import Path
import re

from measure import invoke, pair
from store import digest, canonical, parse, need
import direct

KEYS = tuple(b"QT_FEATURE_" + k for k in (b"sharedmemory", b"systemsemaphore", b"library", b"permissions"))
LEVELS = ("-g0", "-g", "-g2")
BASIC = ("-std=gnu++20", "-O0", "-quiet", "-nostdinc", "-fdiagnostics-color=never")
EXTRA = ("-fPIC", "-Werror=date-time", "-Werror", "-DQT_GUI_LIB", "-DQT_CORE_LIB",
         "-D_GNU_SOURCE", "-Wno-attributes", "-frandom-seed=regions", "-frandom-seed=features")
DEFINE = re.compile(rb"#define (QT_FEATURE_[A-Za-z0-9_]+|QT_THREADSAFE_CLOEXEC) (-?1)")


def options(flags):
    return (all(flags.count(s) == 1 for s in BASIC)
            and sum(s.startswith("-g") for s in flags) == 1
            and any(s in LEVELS for s in flags)
            and all(s in BASIC + EXTRA + LEVELS or s.startswith(("-isystem/", "-I/")) for s in flags))


def switch(data, key):
    """Return the sole admissible successor of this selected header."""
    if key not in KEYS or not data.endswith(b"\n") or not data.isascii() or b"\r" in data:
        return None
    rows = data.split(b"\n")
    names = set()
    for i, line in enumerate(rows):
        if not line:
            continue
        m = DEFINE.fullmatch(line)
        if not m or m[1] in names:
            return None
        names.add(m[1])
        if m[1] == key:
            rows[i] = b"#define " + key + (b" -1" if m[2] == b"1" else b" 1")
    return b"\n".join(rows) if key in names else None


def action(tool, src, header, key):
    return digest(canonical([tool.identities, tool.env, tool.flags, str(Path.cwd()),
                             str(src.resolve()), str(header.resolve()), key.decode("ascii")]))


def inspect_preprocessor(tool, src, key, header, dep):
    """Report refusal or a digest. Only the exact reviewed command family is supported."""
    macro = re.compile(rb"^#(?:define|undef)[ \t]+" + re.escape(key) + rb"\b.*$", re.M)
    line, = macro.findall(header)
    hashes = []
    for mode in ("-dD", "-dU", "-dM"):
        status, err, data, d = invoke(tool, tool.ref, src, mode)
        if status or err or not data or d != dep:
            return "preprocessor", None
        if mode in ("-dD", "-dM") and macro.findall(data) != [line]:
            return "definition-history", None
        if mode == "-dU" and macro.search(data):
            return "observed", None
        if mode == "-dU":
            hashes.append(digest(data))
        elif mode == "-dD":
            # Keep line markers, undefinitions, and every other definition.
            hashes.append(digest(macro.sub(b"#define " + key + b" @", data)))
    return None, digest(canonical(hashes))


@dataclass
class Entry:
    action: str
    successor: bytes
    pre: str
    names: list
    fingerprint: str
    assembly: bytes
    dep: bytes


def record(tool, src, header, key, base):
    try:
        return _record(tool, src, header, key, base)
    except (ValueError, OSError):
        return "invalid-input"


def _record(tool, src, header, key, base):
    if not options(tool.flags):
        return "options"
    if header.name != "qtcore-config.h" or header.is_symlink() or src.is_symlink():
        return "input"
    status, diagnostics, asm, dep, events, search = base
    if status or diagnostics or not asm or not dep:
        return "baseline"
    names = direct.queries(search)
    data, stamp, target = direct.inspect(names, dep, header)
    parse(events)
    prefix = b"f %d %d " % target
    if [x for x in events.splitlines() if x.startswith(prefix)] != [prefix + str(len(data)).encode()]:
        return "visit-count"
    successor = switch(data, key)
    if not successor:
        return "header"
    reason, pre = inspect_preprocessor(tool, src, key, data, dep)
    if reason:
        return reason
    return Entry(action(tool, src, header, key), successor, pre, names, stamp, asm, dep)


def check(tool, src, header, key, entry):
    if isinstance(entry, str):
        return entry
    if header.name != "qtcore-config.h" or header.is_symlink() or src.is_symlink():
        return "input"
    if not options(tool.flags) or action(tool, src, header, key) != entry.action:
        return "action"
    data, stamp, _ = direct.inspect(entry.names, entry.dep, header)
    if data != entry.successor:
        return "edit"
    if stamp != entry.fingerprint:
        return "inputs"
    reason, pre = inspect_preprocessor(tool, src, key, data, entry.dep)
    if reason:
        return reason
    if pre != entry.pre:
        return "preprocessed-bytes"
    return "candidate"


def checked(tool, src, header, key, entry):
    try:
        decision = check(tool, src, header, key, entry)
    except (ValueError, OSError):
        decision = "invalid-input"
    current = pair(tool, src)
    if decision == "candidate":
        need((0, b"", entry.assembly, entry.dep) == current[:4], "false acceptance")
    return decision, current
