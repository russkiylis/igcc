# SPDX-License-Identifier: GPL-3.0-or-later
"""Edit-session planning and output checks. Only verified routes can publish an object."""
from contextlib import contextmanager
import json
import os
import re
from subprocess import TimeoutExpired
from threading import Lock
from time import monotonic_ns

from driver import Job, digest
from pipeline import Parser, compile_edit
from planner import select
import routes
from routes import need, plan
from workers import Slot, Slots as Pool, output_paths, publish, same, second_cut, stamp


# An offset is only a suggestion. libcpp must actually stop at this byte
# after completing the directive, then validate the prefix on each request.
INCLUDE = re.compile(rb'[ \t]*#[ \t]*include[ \t]+(?:"[a-zA-Z0-9_./+-]+"|<[a-zA-Z0-9_./+-]+>)'
                     rb'[ \t]*(?://[\x20-\x3e\x40-\x5b\x5d-\x7e]*)?\n')
TRIVIA = re.compile(rb'[ \t]*(?://[\x20-\x3e\x40-\x5b\x5d-\x7e]*)?\n')
LIMIT = 65536


def boundary(data):
    cut = end = 0
    for line in data[:LIMIT].splitlines(keepends=True):
        if TRIVIA.fullmatch(line):
            end += len(line)
        elif INCLUDE.fullmatch(line):
            end += len(line)
            cut = end
        else:
            break
    need(0 < cut < len(data), "need a complete leading #include block and some code")
    return cut


class Index(routes.Index):
    def __init__(self, folder, env, minimum, slots):
        super().__init__(folder, env, minimum)
        self.slots = slots

    def read(self, refresh=False):
        key = self.fingerprint()
        self.slots.begin()
        if not refresh and self.identity == key:
            return self.tasks, True
        rows = json.loads(plan.regular(self.folder/"compile_commands.json", plan.MAX_DB))
        tasks = select(rows, self.folder, self.env, self.minimum)
        need(self.fingerprint() == key, "database changed while planning")
        if self.identity is not None:
            self.slots.close()
        self.identity, self.tasks = key, tasks
        return tasks, False


def group(task):
    # Task.group is intentionally common to related files in lab2. A unique
    # parse must never be keyed only by two directories and a set of flags.
    return task if task.mode == "single" else task.group


def failure(value, event):
    if not (value.status or value.diagnostics):
        return None
    event.update(status=value.status, diagnostic_bytes=len(value.diagnostics),
                 diagnostic_sha256=digest(value.diagnostics))
    if value.status == 125 and b"igcc-resume:" in value.diagnostics:
        if b"include search changed" in value.diagnostics:
            return "changed search"
        if b"time-dependent macro" in value.diagnostics:
            return "time macro"
        return "prefix refused"
    return "diagnostic" if value.status in (0, 1) else "compiler failure"


class Lane(Slot):
    """One process family per active group. A single-file parent belongs to its exact source."""
    owner = None
    overlap = False

    def close(self, force=False):
        self.owner = None
        super().close(force)

    def perform(self, task, check, editing, event):
        source = task.path
        need(source.resolve(strict=True) == source, "indirect source")
        old = stamp(source)
        single = task.mode == "single"
        if single:
            data = plan.regular(source, plan.MAX_SOURCE, LIMIT+1)
            try:
                cut = boundary(data)
            except ValueError:
                return "no leading includes"
            key = (task, data[:cut])
        else:
            cut, data = task.read()
            key = task.group

        output_paths(task)
        job = Job(task.folder, source, self.directory, list(task.flags), cut, task.output)
        if key != self.group:
            self.close()
            engine = self.engine/("nested" if task.mode == "nested" else "cxx")
            self.parent = Parser(job, engine).__enter__()
            self.group = key
            event.update(setup_ns=self.parent.setup_ns, tokens=self.parent.tokens,
                         rss_kib=self.parent.rss_kib, search=self.parent.observe())
            if single:
                event["prefix_bytes"] = cut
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
        if not single:
            event["body"] = bool(p.active)
        if editing and self.overlap and (single or p.active):
            event["overlap"] = True
            value = compile_edit(p, task)
        elif single:
            value = p.compile()
        elif p.active:
            value = p.edit(source)
        else:
            value = p.sibling(source)
        event.update(trial_ns=value.elapsed, **value.detail)
        reason = failure(value, event)
        if reason:
            return reason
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
        if single or check:
            event["object"] = digest(value.obj)
        if old != stamp(source):
            return "changed source"
        publish(task, value, job.obj.stat().st_mode)
        self.owner = group(task)
        return "shared"

    def compile(self, task, check, editing, event):
        try:
            return super().compile(task, check, editing, event)
        except (TimeoutExpired, RuntimeError):
            self.close(force=True)
            return "compiler unavailable"


class Direct:
    """An explicit reason for keeping the original CMake command."""
    index = None

    def __init__(self, reason):
        self.reason = reason

    def compile(self, task, check, editing, event):
        return self.reason


class Slots(Pool):
    def __init__(self, root, count, engine, *, overlap=False):
        self.overlap = overlap and count > 1
        self.lock = Lock()
        self.all = [Lane(root, i, engine) for i in range(count)]
        self.rounds = 0
        self.remaining = 0

    def begin(self):
        # The CMake process and all calls for the previous round have joined.
        # Keep the cost bounded when an edited header invalidates many files.
        with self.lock:
            need(not any(s.busy for s in self.all), "unfinished build")
            self.remaining = len(self.all)
            self.rounds += 1

    @contextmanager
    def reserve(self, task):
        single = task.mode == "single"
        key = group(task)
        if single and self.rounds == 1 and not (task.folder/task.output).is_file():
            yield Direct("initial build")
            return
        with self.lock:
            def rank(s):
                found = s.owner == key
                active = found and (single or (s.parent is not None and s.parent.active == task.path))
                return not active, not found, s.owner is not None, s.last
            lane = min((s for s in self.all if not s.busy), key=rank, default=None)
            if lane and single and lane.owner != key:
                if self.remaining:
                    self.remaining -= 1
                else:
                    lane = Direct("edit limit")
            if isinstance(lane, Lane):
                # A second concurrent launcher cannot start a second stream.
                lane.overlap = self.overlap and not any(other.busy for other in self.all)
                lane.busy = True
        try:
            yield lane
        finally:
            if isinstance(lane, Lane):
                with self.lock:
                    lane.last = monotonic_ns()
                    lane.busy = False
