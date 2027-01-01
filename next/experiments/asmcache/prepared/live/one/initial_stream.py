# SPDX-License-Identifier: GPL-3.0-or-later
"""Speculative assembly of the initial -S stream in a private scratch tree."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
import os
import select
import signal
import stat
import subprocess
from tempfile import TemporaryFile
from threading import Event
from time import monotonic, monotonic_ns as now

from driver import require, ENV, TIMEOUT

LIMIT = 1 << 28


@dataclass
class Feed:
    begin: int
    last: int
    end: int
    early: int
    data: bytearray


def transmit(stream, data, deadline, refused):
    """Never block indefinitely if as stops draining its input or the producer fails."""
    view = memoryview(data)
    while view:
        left = deadline-monotonic()
        require(left > 0 and not refused.is_set(), "feed stopped")
        if not select.select([], [stream], [], min(left, .2))[1]:
            continue
        try:
            written = os.write(stream, view)
        except BlockingIOError:
            continue
        require(written > 0, "dead assembler")
        view = view[written:]


def follow(source, target, command, cwd, finished, refused, *, consumed=None, timeout=TIMEOUT):
    """Keep the exact sent bytes. EOF is provisional until the producer has returned."""
    begin = now()
    deadline = monotonic()+timeout
    require(not os.path.lexists(target), "existing output")
    with os.fdopen(os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as src, \
         TemporaryFile(dir=target.parent) as messages:
        fd = src.fileno()
        initial = os.fstat(fd)
        require(stat.S_ISREG(initial.st_mode) and initial.st_uid == os.getuid()
                and initial.st_nlink == 1 and initial.st_size < LIMIT, "input file")
        sent, last, early = bytearray(), 0, 0
        proc = subprocess.Popen([*command, "-x", "assembler", "-c", "-", "-o", target], cwd=cwd, env=ENV,
                                start_new_session=True, stdin=subprocess.PIPE, stdout=messages,
                                stderr=messages, bufsize=0)
        try:
            stream = proc.stdin.fileno()
            os.set_blocking(stream, False)
            while True:
                complete = finished.is_set()
                require(not refused.is_set() and monotonic() < deadline, "stopped")
                chunk = os.pread(fd, 1 << 18, len(sent))
                if chunk:
                    require(len(sent)+len(chunk) < LIMIT, "large assembly")
                    transmit(stream, chunk, deadline, refused)
                    sent.extend(chunk)
                    last = now()
                    if not finished.is_set():
                        early = len(sent)
                        if consumed is not None:
                            consumed.set()
                    continue
                if complete:
                    break
                require(proc.poll() is None, "early assembler exit")
                finished.wait(.005)
            proc.stdin.close()
            final = os.fstat(fd)
            require(final.st_nlink == 1 and 0 < early <= len(sent) == final.st_size
                    and os.path.samestat(final, source.lstat()), "truncated or late input")
            while proc.poll() is None:
                left = deadline-monotonic()
                require(left > 0 and not refused.is_set(), "assembler timeout")
                try:
                    proc.wait(timeout=min(.2, left))
                except subprocess.TimeoutExpired:
                    pass
            end = now()
            require(not proc.returncode and os.fstat(messages.fileno()).st_size == 0,
                    "assembler status")
            out = target.lstat()
            require(stat.S_ISREG(out.st_mode) and out.st_uid == os.getuid()
                    and out.st_nlink == 1 and 0 < out.st_size < LIMIT, "assembler output")
            return Feed(begin, last, end, early, sent)
        finally:
            proc.stdin.close()
            if proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait()


@contextmanager
def session(source, target, command, cwd, **options):
    """A failed compiler or derivation cancels assembly before ordinary GCC can run."""
    finished, refused = Event(), Event()
    with ThreadPoolExecutor(max_workers=1) as executor:
        task = executor.submit(follow, source, target, command, cwd, finished, refused, **options)
        try:
            yield finished, task
            require(finished.is_set(), "producer still open")
            task.result()
        finally:
            refused.set()
            finished.set()


def check(feed, expected, ready, compiled, loaded, derive_at):
    require(feed.data == expected and ready <= feed.begin < compiled <= feed.end
            and feed.begin < feed.last <= feed.end and compiled <= loaded <= derive_at,
            "stream integrity or timing")
    return dict(stream_bytes=len(feed.data), early_bytes=feed.early,
                stream_start_ns=feed.begin-ready, stream_tail_ns=feed.end-feed.last,
                stream_overlap_ns=min(feed.end, loaded)-feed.begin,
                derive_delay_ns=derive_at-loaded)
