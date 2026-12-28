# SPDX-License-Identifier: GPL-3.0-or-later
"""Conservative CMake compile database reader. No subprocesses, shell or response files."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shlex
import stat

MAX_DB = 128 << 20
MAX_SOURCE = 8 << 20
BANNER = rb'(?:(?://[\x20-\x3e\x40-\x5b\x5d-\x7e]*)?\n)*'
LEAF = rb'[a-zA-Z_0-9][a-zA-Z_0-9.-]*'
OUTER = re.compile(rb'(' + BANNER + rb')#include "((?:\.\./)?' + LEAF + rb')"\n')
INNER = re.compile(BANNER + rb'#pragma once\n' + BANNER + rb'#include "(' + LEAF + rb')"\n')
BASENAME = re.compile(r'[a-zA-Z0-9_-][a-zA-Z0-9_.-]*\.cpp')
COMPILER = re.compile(r'(?:[a-z0-9_-]+-)?(?:ig\+\+|g\+\+|c\+\+)(?:-(?:13|14|15|16))?')
STANDARD = re.compile(r'-std=(?:gnu|c)\+\+(?:98|03|0x|11|1y|14|1z|17|2a|20|2b|23|2c|26)')
WARN = re.compile(r'-W[a-zA-Z][a-zA-Z0-9-]*(?:=[a-zA-Z0-9-]+)?')
SAFE = {
    "-w", "-pedantic", "-pedantic-errors", "-pthread", "-ansi", "-pipe",
    "-fPIC", "-fpic", "-fPIE", "-fpie", "-fvisibility-inlines-hidden",
    "-fvisibility=hidden", "-fvisibility=default", "-fvisibility=protected",
    "-fexceptions", "-fno-exceptions", "-frtti", "-fno-rtti",
    "-fno-strict-aliasing", "-fstrict-aliasing", "-fno-omit-frame-pointer",
    "-fomit-frame-pointer", "-ffunction-sections", "-fdata-sections",
    "-fno-common", "-fdiagnostics-color=always", "-fdiagnostics-color=never",
    "-fdiagnostics-color=auto", "-fno-diagnostics-color", "-fdiagnostics-color",
    "-fno-semantic-interposition", "-fno-plt", "-fstack-protector-strong",
    "-fstack-protector", "-fno-stack-protector", "-fwrapv", "-g0", "-m64",
    "-O", "-O0", "-Og", "-O1", "-O2", "-O3", "-Ofast", "-Os", "-Oz",
}
OPERANDS = ("-isystem", "-iquote", "-idirafter", "-I", "-D", "-U")


def need(ok, why):
    if not ok:
        raise ValueError(why)


def regular(path, limit, part=None):
    # Reject symlinks, device files and FIFOs, including a substitution just before open.
    need(stat.S_ISREG(path.lstat().st_mode), "not a regular file")
    flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC
    with os.fdopen(os.open(path, flags), "rb") as f:
        info = os.fstat(f.fileno())
        need(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= limit, "unsupported file size")
        count = info.st_size if part is None else min(part, info.st_size)
        data = f.read(count)
        need(len(data) == count and (part is not None or not f.read(1)), "changed file")
        return data


def valid(arg):
    return isinstance(arg, str) and 0 < len(arg) < 32768 and not arg.startswith("@") and not any(
        c in arg for c in ("\0", "\r", "\n", "\x1b"))


def flags(args, source):
    """Accept the subset for which we can replace only the outputs and dependency switches."""
    need(args and all(valid(s) for s in args), "malformed flags or response file")
    need(COMPILER.fullmatch(Path(args[0]).name), "unsupported compiler or launcher")
    opts = []
    saw = set()
    vals = iter(args[1:])

    def once(k):
        need(k not in saw, "duplicate option or input")
        saw.add(k)

    for a in vals:
        if a == "-c":
            once("-c")
        elif a == source:
            once("input")
        elif a in ("-MD", "-MMD", "-MP"):
            # This is an independent -MD experiment with a fresh private target.
            continue
        elif a in ("-o", "-MT", "-MQ", "-MF"):
            once(a)
            val = next(vals, None)
            need(val and not val.startswith("-"), "missing output argument")
        elif a in OPERANDS:
            val = next(vals, None)
            need(val and not val.startswith("-"), "missing operand")
            opts.extend((a, val))
        elif a.startswith(OPERANDS):
            opts.append(a)
        elif a in SAFE or STANDARD.fullmatch(a) or WARN.fullmatch(a):
            opts.append(a)
        elif re.fullmatch(r'-m(?:arch|tune)=[a-zA-Z0-9_+-]+', a):
            opts.append(a)
        elif a.startswith("-g"):
            raise ValueError("debug info")
        elif a.startswith(("-include", "-imacros", "-fpch")):
            raise ValueError("forced include or PCH")
        else:
            raise ValueError("unsupported flag")
    need({"-c", "input"} <= saw, "missing compile action or input")
    return tuple(opts)


@dataclass(frozen=True)
class Unit:
    path: Path
    cwd: Path
    options: tuple
    cut: int
    prefix: bytes
    inner: bytes | None
    banner: bytes


def read_unit(row):
    need(isinstance(row, dict), "invalid command")
    wd, src = row.get("directory"), row.get("file")
    need(valid(src) and valid(wd) and Path(wd).is_absolute() and Path(src).is_absolute(),
         "absolute CMake paths required")
    p, cwd = Path(src), Path(wd)
    need(str(p) == src and str(cwd) == wd and ".." not in p.parts and ".." not in cwd.parts,
         "non-canonical path")
    need(BASENAME.fullmatch(p.name) and len(p.name) <= 255, "unsupported filename")
    if "arguments" in row:
        args = row["arguments"]
        need(isinstance(args, list) and "command" not in row, "ambiguous command")
    else:
        cmd = row.get("command")
        need(isinstance(cmd, str) and len(cmd) <= (1 << 20), "invalid command string")
        try:
            args = shlex.split(cmd, posix=True)
        except ValueError:
            raise ValueError("invalid command string") from None
    opts = flags(args, src)
    need(cwd.is_dir() and p.parent.is_dir(), "missing directory")
    first = regular(p, MAX_SOURCE, 8193)
    hit = OUTER.match(first)
    need(hit and hit.end() < min(len(first), 8192), "unsupported first include")
    nested = None
    if hit[2] == p.with_suffix(".h").name.encode():
        h = p.with_suffix(".h")
        try:
            head = regular(h, MAX_SOURCE, 8193)
        except (OSError, ValueError):
            head = b""
        inner = INNER.match(head)
        if inner and inner.end() < min(len(head), 8192):
            nested = inner[0]
    return Unit(p, cwd, opts, hit.end(), hit[0], nested, hit[1])


@dataclass(frozen=True)
class Group:
    mode: str
    units: tuple

    @property
    def key(self):
        # Stable for this exact database and tree. No command strings or paths in reports.
        payload = [[self.mode, str(u.path), str(u.cwd), u.options, u.prefix.hex(),
                    u.inner.hex() if u.inner else None] for u in self.units]
        return sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()[:16]


def candidates(rows):
    rejected = Counter()
    parsed = []
    for row in rows:
        try:
            parsed.append(read_unit(row))
        except (OSError, UnicodeError):
            rejected["unreadable source or path"] += 1
        except ValueError as error:
            rejected[str(error)] += 1
    # Ignore repeated compilation of identical sources. In particular, avoid
    # reporting an apparent saving from replaying a duplicate database row.
    count = Counter(u.path for u in parsed)
    groups = defaultdict(list)
    unique = 0
    for u in parsed:
        if count[u.path] != 1:
            rejected["duplicate source"] += 1
            continue
        unique += 1
        common = (u.path.parent, u.cwd, u.options)
        groups["literal", common, u.prefix].append(u)
        if u.inner:
            groups["nested", common, u.banner, u.inner].append(u)
    choices = [Group(key[0], tuple(sorted(items, key=lambda x: str(x.path))))
               for key, items in groups.items() if len(items) >= 2]
    choices.sort(key=lambda g: (-len(g.units), g.mode, g.key))
    need(len({g.key for g in choices}) == len(choices), "group identity collision")
    # A source may also include another member's private header directly.
    # Select disjoint groups, largest first. Do not add overlapping counts.
    chosen = []
    seen = set()
    for g in choices:
        fresh = tuple(x for x in g.units if x.path not in seen)
        if len(fresh) < 2:
            continue
        chosen.append(Group(g.mode, fresh))
        seen.update(x.path for x in fresh)
    keys = [g.key for g in chosen]
    need(len(set(keys)) == len(keys), "ambiguous group")
    info = dict(commands=len(rows), parsed=unique, excluded=dict(sorted(rejected.items())),
                groups=len(chosen), grouped=len(seen), ungrouped=unique-len(seen),
                potential_repeats=len(seen)-len(chosen),
                candidates=[dict(id=g.key, mode=g.mode, files=len(g.units)) for g in chosen])
    return chosen, info


def scan(database):
    raw = regular(database, MAX_DB)
    try:
        rows = json.loads(raw)
    except (ValueError, RecursionError):
        raise ValueError("invalid compilation database") from None
    need(isinstance(rows, list) and len(rows) <= 100000, "invalid command list")
    groups, info = candidates(rows)
    info["database_sha256"] = sha256(raw).hexdigest()
    return groups, info
