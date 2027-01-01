# SPDX-License-Identifier: GPL-3.0-or-later
"""Assemble a private tentative join while GCC validates the rest of the translation unit."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic_ns as now

from boundary import LIMIT, POISON, Product, numbers
from rebuild import one_body
from prepare import r, probe, read, require


def instrument(raw):
    # The plugin has already flushed the assembly prefix before forking its rollback child.
    marker = b'> 0, "checkpoint report");'
    require(raw.count(marker) == 1 and b'check(!fflush(nullptr), "flush");' in raw, "checkpoint")
    return raw.replace(marker, b'> 0 && !fflush(events), "checkpoint report");')


def pread(path, count, *, exact):
    """Read a frozen prefix from a stream whose suffix can still grow."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        st = os.fstat(fd)
        require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_uid == os.getuid()
                and st.st_size < LIMIT, "private stream")
        if exact:
            require(0 < count <= st.st_size, "missing prefix")
        else:
            require(st.st_size <= count, "oversized early events")
            count = st.st_size
        data = os.pread(fd, count, 0)
        require(len(data) == count, "truncated prefix")
        return data
    finally:
        os.close(fd)


def checkpoint(path, finished):
    """Wait until there is a complete checkpoint line. No fabricated 'done' or poison."""
    while True:
        last = finished.is_set()
        try:
            data = pread(path, 1 << 14, exact=False)
        except FileNotFoundError:
            data = b""
        if b"\ncheckpoint " in data and data.endswith(b"\n"):
            lines = r.lines(data)
            if lines[-1].startswith("done "):
                lines.pop()
            require(2 <= len(lines) <= 33 and lines[-1].startswith("checkpoint "), "early events")
            return lines
        require(not last and not data.startswith(b"continued "), "no checkpoint")
        finished.wait(0.015)


def prefix(base, path, lines, through, mapped):
    """Check all replacements, symbols and gaps before using the completed prefix."""
    first, old_cut, new_cut = numbers(lines[-1][len("checkpoint "):], 3)
    require(first == through+1 and 1 < first <= len(base.index)
            and old_cut == base.index[first-1][0] and 0 < old_cut < len(base.assembly)
            and 0 < new_cut < LIMIT and new_cut + len(base.assembly)-old_cut < LIMIT
            and len(mapped) == len(lines)-1, "bad checkpoint")
    data = pread(path, new_cut, exact=True)
    require(POISON not in data, "poisoned prefix")
    left = right = previous = 0
    for line, match in zip(lines[:-1], mapped.values(), strict=True):
        i, a, b, c, d = numbers(line, 5)
        require(previous < i < first and i in match and (a, b) == base.index[i-1]
                and left <= a < b <= old_cut and right <= c < d <= new_cut
                and base.assembly[left:a] == data[right:c], "prefix differs")
        original, edited = one_body(base.assembly[a:b]), one_body(data[c:d])
        require(original[:2] == edited[:2] and original[3] == edited[3] and original[2] != edited[2],
                "unrecognized edit")
        previous, left, right = i, b, d
    require(base.assembly[left:old_cut] == data[right:new_cut], "different final gap")
    return data, old_cut


def assemble(job, directory, base, source, through, mapped, finished):
    lines = checkpoint(job.out/"events", finished)
    observed = now()
    data, old_cut = prefix(base, source, lines, through, mapped)
    asm, obj = directory/"sample.s", directory/"sample.o"
    with asm.open("xb") as fp:
        fp.write(data)
        fp.write(memoryview(base.assembly)[old_cut:])
    start = now()
    proc = r.run([r.TOOL, "-c", asm, "-o", obj], job.cwd)
    end = now()
    require(not proc.returncode and not proc.stdout and not proc.stderr, "tentative assembly")
    return asm, obj, observed, start, end


def replay(job, plugin, base, state, through, parser, mapped):
    """Nothing leaves the temporary directory until the normal complete join agrees."""
    r.reset(job)
    events = job.out/"events"
    require(not os.path.lexists(events) and state.is_file(), "replay files")
    cmd = job.command(r.TOOL, assembly=True)
    cmd[1:1] = [f"-fplugin={plugin}", f"-fplugin-arg-delta-rollback={state}",
                f"-fplugin-arg-delta-events={events}", f"-fplugin-arg-delta-through={through}"]
    finished = Event()
    start = now()
    with TemporaryDirectory(prefix="tentative-", dir=job.out) as temp:
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(assemble, job, Path(temp), base, parser.job.asm,
                                     through, mapped, finished)
            try:
                proc = parser.worker(cmd, job.cwd)
            finally:
                finished.set()
            compiled = now()
            require(not proc.returncode and not proc.stdout and not proc.stderr and job.dep.is_file(),
                    "partial compilation")
            partial = read(job.asm)
            full = read(events, 1 << 24)
            joined, stats = r.join(base.assembly, partial, base.index, full, through)
            stats["discarded"] = probe.anchored.tail(base, partial, stats)
            joined_at = now()
            asm, obj, detected, launched, ended = future.result()
        require(read(asm) == joined, "early and final joins differ")
        job.asm.rename(job.out/"poisoned.bin")
        candidate = Product(0, b"", read(obj), read(job.dep), now()-start, {}).success()
    stats.update(compile_ns=compiled-start, prepare_ns=joined_at-compiled,
                 assemble_ns=ended-launched, checkpoint_ns=detected-start,
                 launch_ns=launched-detected, after_checkpoint_ns=max(0, compiled-detected),
                 overlap_ns=max(0, min(joined_at, ended)-launched))
    return candidate, joined, stats
