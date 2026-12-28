# SPDX-License-Identifier: GPL-3.0-or-later
"""Map exact CMake/Ninja invocations to conservative parser groups.

No database command is executed. Launcher requests consist of one digest.
Generated QML sources are checked only after their CMake generator has run.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import shlex
import stat
import sys

HERE = Path(__file__).resolve().parent
if not (HERE/"plan.py").is_file():
    sys.path.insert(0, str(HERE.parent/"lab"))
import plan

TOOLCHAIN = "/usr/lib/igcc/toolchains/16/bin/g++"
COMPILERS = frozenset(("/usr/bin/ig++", TOOLCHAIN))
WATCHED = tuple(json.loads(line.rstrip(",")) for line in (HERE/"environment.inc").read_text().splitlines()
                if line.startswith('"'))
BLOCK_ENV = ("COMPILER_PATH", "GCC_EXEC_PREFIX", "GCC_COMPARE_DEBUG", "GCC_EXTRA_DIAGNOSTIC_OUTPUT",
             "DEPENDENCIES_OUTPUT", "SUNPRO_DEPENDENCIES", "LD_PRELOAD", "LD_AUDIT", "IGCC_EXPERIMENT_CUT",
             "IGCC_EXPERIMENT_NESTED")
EXTRA = frozenset(("-fstack-clash-protection", "-fcf-protection=full", "-ftrivial-auto-var-init=pattern"))
OBJECT = re.compile(r"(?:[A-Za-z0-9_.+-]+/)*CMakeFiles/[A-Za-z0-9_.+-]+[.]dir/(?:[A-Za-z0-9_.+-]+/)*"
                    r"[A-Za-z0-9_][A-Za-z0-9_.-]*[.]cpp[.]o")
QML = re.compile(rb"// /[A-Za-z0-9_./-]{0,1018}[A-Za-z0-9_.-]\.qml\n#include <QtQml/qqmlprivate\.h>\n")
need = plan.need


def signature(cwd, args, env):
    fields = [cwd]
    for name in WATCHED:
        fields.extend(("1", env[name]) if name in env else ("0",))
    fields.extend(args)
    h = sha256()
    for x in fields:
        h.update(os.fsencode(x))
        h.update(b"\0")
    return h.digest()


def enabled(env):
    return (not any(k in env for k in BLOCK_ENV) and env.get("IGCC_DISABLE", "0") == "0"
            and env.get("IGCC_GCC", "16") in ("", "16") and env.get("IGCC_TRACE", "0") == "0"
            and env.get("IGCC_CACHE", "0") == "0" and env.get("IGCC_PIPE", "0") == "0")


@dataclass(frozen=True)
class Task:
    folder: Path
    path: Path
    output: str
    compiler: str
    flags: tuple
    mode: str
    first: bytes
    inner: bytes | None

    @property
    def group(self):
        return (self.folder, self.compiler, self.flags, self.path.parent, Path(self.output).parent,
                self.mode, self.first, self.inner)

    @property
    def command(self):
        return [self.compiler, *self.flags, "-MD", "-MT", self.output, "-MF", self.output+".d",
                "-o", self.output, "-c", str(self.path)]

    def read(self):
        data = plan.regular(self.path, plan.MAX_SOURCE, 8193)
        if self.mode == "qml":
            match = QML.match(data)
            need(match and match.end() < len(data), "generated prefix")
            return match.end(), data
        match = plan.OUTER.match(data)
        need(match and match.end() < min(len(data), 8192), "new prefix")
        if self.mode == "nested":
            header = self.path.with_suffix(".h")
            need(match[1] == self.first and match[2] == os.fsencode(header.name), "different header")
            body = plan.regular(header, plan.MAX_SOURCE, 8193)
            need(body.startswith(self.inner) and len(body) > len(self.inner), "private header changed")
        else:
            need(match[0] == self.first, "different prefix")
        return match.end(), data


QUOTED = re.compile(r"""['"\\]""")
OTHER_SPACE = re.compile(r"[^\S \t\r\n]")


@lru_cache(maxsize=2048)
def unquote(part):
    # Most CMake definitions recur in every translation unit of a target.
    # A fragment with unmatched quotes or a trailing escape must be parsed
    # in context, including whitespace that may be part of an argument.
    result = shlex.split(part)
    need(len(result) == 1, "split fragment")
    return result[0]


def split_command(text):
    if OTHER_SPACE.search(text):
        return shlex.split(text)
    parts = text.split()
    if QUOTED.search(text):
        try:
            for i, part in enumerate(parts):
                if QUOTED.search(part):
                    parts[i] = unquote(part)
        except ValueError:
            return shlex.split(text)
    return parts


def candidate(row, folder):
    need(isinstance(row, dict) and row.get("directory") == str(folder), "working directory")
    src, out = row.get("file"), row.get("output")
    need(plan.valid(src) and plan.valid(out) and OBJECT.fullmatch(out), "nonstandard paths")
    path, target = Path(src), Path(out)
    need(path.is_absolute() and str(path) == src and ".." not in path.parts
         and plan.BASENAME.fullmatch(path.name) and len(path.name) <= 255, "source path")
    need(target.name == path.name+".o" and not target.is_absolute() and str(target) == out
         and ".." not in target.parts, "object path")
    if "arguments" in row:
        args = row["arguments"]
        need(isinstance(args, list) and "command" not in row, "ambiguous command")
    else:
        need(isinstance(row.get("command"), str) and len(row["command"]) <= 1 << 20, "command")
        args = split_command(row["command"])
    need(len(args) >= 5 and all(plan.valid(a) for a in args) and args[0] in COMPILERS
         and args[-4:] == ["-o", out, "-c", src], "compiler or suffix")
    flags = tuple(args[1:-4])
    checked = [a for a in args if a not in EXTRA]
    need(plan.flags(checked, src) == tuple(a for a in flags if a not in EXTRA), "output or dependency flags")
    # Do not drop a standalone flag which is really a value for -D/-I.
    need(not any(a in EXTRA and b in plan.OPERANDS for b, a in zip(flags, flags[1:])), "flag operand")
    common = (folder, path, out, args[0], flags)
    if (path.parent.name == "qmlcache" and path.name.endswith("_qml.cpp")
            and path.is_relative_to(folder)):
        return [Task(*common, "qml", b"", None)]
    row = dict(directory=str(folder), file=src, arguments=checked)
    unit = plan.read_unit(row)
    result = [Task(*common, "literal", unit.prefix, None)]
    if unit.inner:
        result.append(Task(*common, "nested", unit.banner, unit.inner))
    return result


def select(rows, folder, env, minimum=2):
    need(isinstance(rows, list) and len(rows) <= 250000, "invalid compile database")
    need(minimum >= 2, "minimum group size")
    if not enabled(env):
        return {}
    counts = [Counter(r[field] for r in rows if isinstance(r, dict) and isinstance(r.get(field), str))
              for field in ("file", "output")]
    groups = defaultdict(list)
    for row in rows:
        try:
            tasks = candidate(row, folder)
        except (OSError, UnicodeError, ValueError):
            continue
        if counts[0][str(tasks[0].path)] != 1 or counts[1][tasks[0].output] != 1:
            continue
        for task in tasks:
            groups[task.group].append(task)
    used = set()
    selected = {}
    for group in sorted(groups.values(), key=lambda g: (-len(g), g[0].mode, str(g[0].path))):
        rest = [x for x in group if x.path not in used]
        if len(rest) < minimum:
            continue
        for task in rest:
            key = signature(folder, task.command, env)
            need(key not in selected, "duplicate invocation")
            used.add(task.path)
            selected[key] = task
    return selected


def database(folder, env, minimum):
    data = plan.regular(folder/"compile_commands.json", plan.MAX_DB)
    return select(json.loads(data), folder, env, minimum)


class Index:
    """Keep command fingerprints, never compiler products, across interactive builds.

    The current invocation and on-disk source prefix must still match. A changed
    source can lose eligibility. An explicit reload discovers newly eligible
    files even when the compilation database has not changed.
    """
    def __init__(self, folder, env, minimum):
        self.folder = folder
        self.env = env.copy()
        self.minimum = minimum
        self.identity = None
        self.tasks = {}

    def fingerprint(self):
        st = (self.folder/"compile_commands.json").lstat()
        need(stat.S_ISREG(st.st_mode), "invalid compilation database")
        return st.st_dev, st.st_ino, st.st_size, st.st_ctime_ns, st.st_mtime_ns

    def read(self, refresh=False):
        key = self.fingerprint()
        if refresh or self.identity != key:
            tasks = database(self.folder, self.env, self.minimum)
            need(self.fingerprint() == key, "database changed while planning")
            self.identity, self.tasks = key, tasks
            return tasks, False
        return self.tasks, True
