# SPDX-License-Identifier: GPL-3.0-or-later
"""Bounded, ephemeral parser processes for an opted-in CMake build."""
from contextlib import contextmanager
import os
from pathlib import Path
import re
import stat
import sys
from tempfile import NamedTemporaryFile
from threading import Lock
from time import monotonic_ns

from routes import HERE, need

if not (HERE/"branch.py").is_file():
    sys.path.insert(0, str(HERE.parent/"experiments/watch"))
from branch import Branch, Job
from driver import digest

INCLUDE = re.compile(rb'#include (?:"[A-Za-z0-9_./+-]+"|<[A-Za-z0-9_./+-]+>)\n')
IFDEF = re.compile(rb'#ifn?def [A-Za-z_][A-Za-z0-9_]*\n')


def second_cut(data, first):
    # Only whole physical lines after a known first include. Do not try
    # to follow arbitrary directives, comments, nesting or continuations.
    pos = first
    depth = 0
    cut = first
    for line in data[first:].splitlines(keepends=True):
        if line == b"\n":
            pass
        elif IFDEF.fullmatch(line) and not depth:
            depth = 1
        elif line == b"#endif\n" and depth:
            depth = 0
        elif not INCLUDE.fullmatch(line):
            break
        pos += len(line)
        if not depth:
            cut = pos
    return cut if cut < min(len(data), 8192) else first


def output_paths(task):
    obj = task.folder/task.output
    need(obj.parent.resolve(strict=True) == obj.parent and obj.parent.is_dir(), "indirect output")
    dep = obj.with_name(obj.name+".d")
    for path in (obj, dep):
        try:
            old = path.lstat()
        except FileNotFoundError:
            continue
        need(stat.S_ISREG(old.st_mode) and old.st_nlink == 1 and old.st_uid == os.geteuid()
             and os.access(path, os.W_OK), "nonregular or shared output")
    return obj, dep


def publish(task, product, default_mode=0o600):
    # Stage both files on the destination filesystem. Install the object
    # last. A failure causes the client to invoke its original compiler.
    obj, dep = output_paths(task)
    staged = []
    try:
        for dest, data in ((dep, product.deps), (obj, product.obj)):
            with NamedTemporaryFile(dir=dest.parent, prefix=".igcc-", delete=False) as f:
                staged.append((Path(f.name), dest))
                f.write(data)
                try:
                    mode = dest.lstat().st_mode
                except FileNotFoundError:
                    mode = default_mode
                os.fchmod(f.fileno(), mode & 0o666)
        for tmp, dest in staged:
            tmp.replace(dest)
    finally:
        for tmp, _ in staged:
            tmp.unlink(missing_ok=True)


def stamp(path):
    s = path.lstat()
    need(stat.S_ISREG(s.st_mode), "source changed")
    return s.st_dev, s.st_ino, s.st_ctime_ns, s.st_mtime_ns, s.st_size


def same(left, right):
    return all(getattr(left, k) == getattr(right, k) for k in ("diagnostics", "status", "obj", "deps"))


class Slot:
    def __init__(self, root, idx, engine):
        self.index, self.engine = idx, engine
        self.directory = root/str(idx)
        self.directory.mkdir(mode=0o700)
        self.group = self.parent = None
        self.last = 0
        self.busy = False

    def close(self, force=False):
        old = self.parent
        self.parent = self.group = None
        if old:
            old.close(force=force)

    def perform(self, task, check, editing, event):
        source = task.path
        original = stamp(source)
        cut, data = task.read()
        output_paths(task)
        job = Job(task.folder, source, self.directory, list(task.flags), cut, task.output)
        if task.group != self.group:
            self.close()
            engine = self.engine/("nested" if task.mode == "nested" else "cxx")
            self.parent = Branch(job, engine).__enter__()
            self.group = task.group
            event.update(setup_ns=self.parent.setup_ns, tokens=self.parent.tokens,
                         rss_kib=self.parent.rss_kib, search=self.parent.observe())
        p = self.parent
        if p.prefix_diagnostics:
            return "prefix diagnostic"
        if p.active and p.active != source:
            event["leave_ns"] = p.leave()
        if editing and task.mode == "nested" and not p.active:
            promotion = p.promote(source, second_cut(data, cut))
            event["promotion_ns"] = promotion["ns"]
            if promotion["status"]:
                return "promotion refused"
        event["body"] = bool(p.active)
        value = p.edit(source) if p.active else p.sibling(source)
        event.update(trial_ns=value.elapsed, **value.detail)
        if value.status or value.diagnostics:
            event.update(status=value.status, diagnostic_bytes=len(value.diagnostics),
                         diagnostic_sha256=digest(value.diagnostics))
        if value.status == 125 and b"igcc-resume:" in value.diagnostics:
            return ("changed search" if b"include search changed" in value.diagnostics
                    else "time macro" if b"time-dependent macro" in value.diagnostics
                    else "prefix refused")
        if value.diagnostics or value.status:
            return "diagnostic" if value.status in (0, 1) else "compiler failure"
        if not (value.obj and value.deps and value.deps.startswith(task.output.encode()+b":")
                and os.fsencode(source) in value.deps and b".gch" not in value.deps):
            return "invalid outputs"
        if check:
            reference = job.direct(task.compiler)
            event["check_ns"] = reference.elapsed
            if not same(value, reference):
                event["different"] = [k for k in ("obj", "deps", "diagnostics", "status")
                                      if getattr(value, k) != getattr(reference, k)]
                return "mismatch"
            event["object"] = digest(value.obj)
        if original != stamp(source):
            return "changed source"
        publish(task, value, job.obj.stat().st_mode)
        return "shared"

    def compile(self, task, check, editing, event):
        try:
            result = self.perform(task, check, editing, event)
        except (OSError, ValueError, TimeoutError) as exc:
            result = "setup refused" if "igcc-resume:" in str(exc) else type(exc).__name__
        if result != "shared":
            self.close(force=True)
        return result


class Slots:
    def __init__(self, root, count, engine):
        self.lock = Lock()
        self.all = [Slot(root, i, engine) for i in range(count)]

    @contextmanager
    def reserve(self, task):
        with self.lock:
            # Prefer an existing editor state, then the matching parser,
            # then an empty or least recently used slot.
            def rank(s):
                warm = s.parent and s.parent.active == task.path and s.group == task.group
                return not warm, s.group != task.group, s.group is not None, s.last

            slot = min((s for s in self.all if not s.busy), key=rank, default=None)
            if slot:
                slot.busy = True
        try:
            yield slot
        finally:
            if slot:
                with self.lock:
                    slot.busy, slot.last = False, monotonic_ns()

    def close(self):
        for slot in self.all:
            try:
                slot.close()
            except (OSError, ValueError, TimeoutError):
                slot.close(force=True)
