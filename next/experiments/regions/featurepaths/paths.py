# SPDX-License-Identifier: GPL-3.0-or-later
"""Small independent reference for path selection on a frozen POSIX tree."""
from collections import deque
from dataclasses import dataclass
import errno
import os
import stat


@dataclass(frozen=True)
class Selection:
    spelling: bytes
    nodes: tuple
    canonical: bytes | None
    error: int | None


def attributes(st):
    return st.st_dev,st.st_ino,st.st_mode,st.st_uid,st.st_gid


def check(ok):
    if not ok:
        raise ValueError("ambiguous selection")


def observe(raw,*,frozen=False):
    """Bind exact spelling, traversed objects, link bytes and failed prefix.

    This intentionally repeats the kernel lookup. It is a differential
    oracle for faster per-build implementations, not a filesystem watcher.
    """
    check(frozen is True and type(raw) is bytes and raw and b"\0" not in raw and
          len(raw)<=4096 and not raw.startswith(b"//"))
    try:
        observed = os.stat(raw)
        failure = None
    except OSError as exc:
        if exc.errno not in (errno.ENOENT,errno.ENOTDIR):
            raise
        observed,failure = None,exc.errno

    path = raw if raw.startswith(b"/") else os.getcwdb().rstrip(b"/")+b"/"+raw
    nodes = [(b"/",attributes(os.lstat(b"/")),None)]
    pieces = []
    pending = deque(path.split(b"/")[1:])
    links = 0
    while pending:
        part = pending.popleft()
        if part in (b"",b"."):
            continue
        if part==b"..":
            if pieces:
                pieces.pop()
            continue
        name = b"/"+b"/".join([*pieces,part])
        try:
            st = os.lstat(name)
        except OSError as exc:
            if exc.errno not in (errno.ENOENT,errno.ENOTDIR):
                raise
            check(failure==exc.errno)
            nodes.append((name,None,None))
            return Selection(raw,tuple(nodes),None,failure)
        target = os.readlink(name) if stat.S_ISLNK(st.st_mode) else None
        nodes.append((name,attributes(st),target))
        if target is not None:
            links += 1
            check(links<=40 and target and len(target)<=4096 and not target.startswith(b"//"))
            if target.startswith(b"/"):
                pieces.clear()
            # In particular, do not simplify a/../b before resolving link a.
            pending.extendleft(reversed(target.split(b"/")))
            continue
        if not stat.S_ISDIR(st.st_mode) and pending:
            check(stat.S_ISREG(st.st_mode) and failure==errno.ENOTDIR)
            return Selection(raw,tuple(nodes),None,failure)
        check(stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode))
        pieces.append(part)
    actual = b"/"+b"/".join(pieces)
    check(failure is None and actual==os.path.realpath(raw,strict=True) and
          attributes(os.lstat(actual))==attributes(observed))
    return Selection(raw,tuple(nodes),actual,None)


def select(names,dependencies,*,frozen=False):
    """Retain probe kind, order and dependency spelling, even for inode aliases."""
    paths = [(n[:1],n[1:]) for n in names]
    check(all(kind in (b"h",b"i",b"p") for kind,_ in paths))
    paths.extend((b"d",name) for name in dependencies)
    result = []
    for kind,path in paths:
        selection = observe(path,frozen=frozen)
        if selection.error is not None:
            check(kind!=b"d")
        else:
            check(kind!=b"p")
            mode = os.stat(path).st_mode
            check(stat.S_ISDIR(mode) if kind==b"i" else stat.S_ISREG(mode))
        result.append((kind,selection))
    return tuple(result)
