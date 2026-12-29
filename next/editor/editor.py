# SPDX-License-Identifier: GPL-3.0-or-later
"""Plan ordinary groups first, then keep unique, actively edited .cpp files warm."""
from contextlib import contextmanager
import json
from pathlib import Path
import subprocess
import sys
from threading import Lock
from time import monotonic_ns

HERE = Path(__file__).resolve().parent
if not (HERE/"focus.py").is_file():
    sys.path.insert(0, str(HERE.parent/"experiments/focus"))
import focus
import routes
from routes import need, plan
from planner import select
import workers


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


class Lane(workers.Slot):
    """A parser belongs to one group or to one exact source and its prefix."""
    def __init__(self, root, idx, engine):
        super().__init__(root, idx, engine)
        self.owner = None

    def close(self, force=False):
        self.owner = None
        super().close(force)

    def perform(self, task, check, editing, event):
        need(task.path.resolve(strict=True) == task.path, "indirect source")
        if task.mode == "single":
            result = focus.Focus.perform(self, task, check, editing, event)
        else:
            result = super().perform(task, check, editing, event)
        if result == "shared":
            self.owner = group(task)
        return result

    def compile(self, task, check, editing, event):
        # A compiler timeout must invalidate the parser and let the original
        # driver print its own diagnostic just like the other rejected trials.
        try:
            return super().compile(task, check, editing, event)
        except (subprocess.TimeoutExpired, RuntimeError):
            self.close(force=True)
            return "compiler unavailable"


class Direct:
    """An explicit reason for keeping the original CMake command."""
    index = None

    def __init__(self, reason):
        self.reason = reason

    def compile(self, task, check, editing, event):
        return self.reason


class Slots(workers.Slots):
    def __init__(self, root, count, engine):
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
                lane.busy = True
        try:
            yield lane
        finally:
            if isinstance(lane, Lane):
                with self.lock:
                    lane.last = monotonic_ns()
                    lane.busy = False
