# SPDX-License-Identifier: GPL-3.0-or-later
"""One pass over the CMake database, with one option check per recurring flag tuple."""
from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
import os
from pathlib import Path

import routes
from routes import Task, need, plan


DEBUG = frozenset(("-g", "-g1", "-g2", "-g3", "-ggdb", "-gdwarf-4", "-gdwarf-5"))
EXTRA = routes.EXTRA | DEBUG


def options(driver, flags):
    """Only the compiler and exact ordered flags can share a validation result.

    The two operands of the suffix were verified separately against the row.
    For plan.flags an ordinary absolute path in the options is either a flag's
    operand or an invalid extra input. It cannot turn a valid option set into
    a different one depending on the name of this particular .cpp.
    """
    if driver not in routes.COMPILERS or any(not isinstance(a,str) for a in flags):
        return None
    normal = tuple(a for a in flags if a not in EXTRA)
    try:
        parsed = plan.flags([driver,*normal,"-o","item.o","-c","/item.cpp"],"/item.cpp")
    except ValueError:
        return None
    if (parsed != normal or any(a in EXTRA and b in plan.OPERANDS for b,a in zip(flags,flags[1:]))):
        return None
    return flags, not DEBUG.isdisjoint(flags)


def decode(row, folder, check):
    name, out = row.get("file"), row.get("output")
    need(row.get("directory")==str(folder) and plan.valid(name) and plan.valid(out)
         and not out.startswith("-") and routes.OBJECT.fullmatch(out),"invalid CMake paths")
    path, obj = Path(name), Path(out)
    need(path.is_absolute() and str(path)==name and ".." not in path.parts
         and plan.BASENAME.fullmatch(path.name) and len(path.name)<=255,"invalid source")
    need(obj.name==path.name+".o" and not obj.is_absolute() and str(obj)==out and ".." not in obj.parts,
         "invalid output")
    if "arguments" in row:
        args = row["arguments"]
        need(isinstance(args,list) and "command" not in row,"ambiguous command")
    else:
        text = row.get("command")
        need(isinstance(text,str) and len(text)<=1<<20,"bad command")
        args = routes.split_command(text)
    need(len(args)>=5 and args[-4:]==["-o",out,"-c",name] and all(isinstance(a,str) for a in args),
         "bad command suffix")
    result = check(args[0],tuple(args[1:-4]))
    need(result is not None,"unsupported options")
    flags, debug = result
    return (folder, path, out, args[0], flags),debug


def routes_for(common, debug):
    folder, src, out, driver, flags = common
    inside = src.parts[:len(folder.parts)] == folder.parts
    single = None if inside else Task(*common,"single",b"",None)
    # GCC may have recorded the macro source path before a switch. Keep a
    # dedicated parser even if a later flag happens to disable verbose output.
    if debug and "-g3" in flags:
        return single, ()
    if inside and src.parent.name=="qmlcache" and src.name.endswith("_qml.cpp"):
        # The actual Qt header is checked by Task.read after the generator runs.
        return None, (Task(*common,"qml",b"",None),)
    if inside and debug:
        return None, ()
    try:
        # Reuse the original file opening, size limits and include rules.
        # The full, checked flags stay in the Task and the invocation digest.
        unit = plan.read_unit(dict(file=str(src),directory=str(folder),
                                   arguments=[driver,"-o",out,"-c",str(src)]))
    except (OSError,ValueError):
        return single, ()
    pair=[Task(*common,"literal",unit.prefix,None)]
    if unit.inner:
        pair.append(Task(*common,"nested",unit.banner,unit.inner))
    return single,pair


def select(rows, folder, env, minimum):
    need(isinstance(rows,list) and len(rows)<=250000 and minimum>=2,"invalid plan")
    if not routes.enabled(env):
        return {}
    counts = [Counter(r[field] for r in rows if isinstance(r,dict) and isinstance(r.get(field),str))
              for field in ("file","output")]
    # Bound both caches to this particular database read. A reload cannot
    # retain options, paths or environment fields from another session.
    check = lru_cache(maxsize=2048)(options)
    groups = defaultdict(list)
    individual = []
    for row in rows:
        if not isinstance(row,dict):
            continue
        try:
            if any(not isinstance(row.get(k),str) or counts[i][row[k]]!=1
                   for i,k in enumerate(("file","output"))):
                continue
            task,pair = routes_for(*decode(row,folder,check))
        except (OSError,ValueError):
            continue
        if task:
            individual.append(task)
        for option in pair:
            groups[option.group].append(option)
    taken = set()
    result = {}

    # Keep routes.signature's exact byte stream. The C launcher always
    # hashes the complete command and is unaware of this prefix cache.
    seed = sha256()
    seed.update(os.fsencode(folder) + b"\0")
    for name in routes.WATCHED:
        seed.update(b"1\0" + os.fsencode(env[name]) + b"\0" if name in env else b"0\0")

    @lru_cache(maxsize=2048)
    def prefix(driver, flags):
        h = seed.copy()
        for field in (driver, *flags):
            h.update(os.fsencode(field) + b"\0")
        return h

    def add(t):
        try:
            h = prefix(t.compiler, t.flags).copy()
            for field in t.command[1+len(t.flags):]:
                h.update(os.fsencode(field) + b"\0")
            key = h.digest()
        except UnicodeError:
            return
        need(key not in result,"duplicate invocation")
        result[key]=t
        taken.add(t.path)

    for group in sorted(groups.values(),key=lambda g:(-len(g),g[0].mode,str(g[0].path))):
        remaining = [t for t in group if t.path not in taken]
        if len(remaining)>=minimum:
            for t in remaining:
                add(t)
    for task in individual:
        if task.path not in taken:
            add(task)
    return result
