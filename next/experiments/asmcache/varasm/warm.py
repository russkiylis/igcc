#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Prepare a single plugin from A, then test each edit with all local checks on the clock."""
from argparse import ArgumentParser
import os
from pathlib import Path
import sys
from time import monotonic_ns as now

import selective as s
from selective import canonical, checked, digest, load, probe, r, read, require


def window(first, keep, limit, count):
    """Never start skipping on a retained function. Keep the rest of the map immutable."""
    require(0 <= first < count and 1 <= limit < count, "bad requested prefix")
    through = max(first, limit)
    while through+1 in keep:
        through += 1
    active = {i for i in keep if through < i <= count}
    require(through < count and active, "no selective suffix")
    return through, active


def prepare(work, job, tool, out, anchor, names):
    # No edited input, line number or choice of cutoff is available to this function.
    rows, info = s.witness(job, tool, out, anchor, names)
    numbers, keep, first = s.policy("previous", rows, anchor, 0)
    inherited = s.previous_text(anchor, s.text_after(anchor, first, keep, entry=True))
    plugin, source_pin = s.build(work, numbers, keep, inherited, entry=True)
    return plugin, r.sha_file(plugin), first, keep, info, source_pin


def one(job, root, state, profile, meta, producer, original, context, seal,
        plugin, image, first, keep, before, edited, changes, reverse):
    job.write(edited)
    if reverse:
        control, assembly = r.ordinary(job)
    start = now()
    require(r.sha_file(plugin) == image and r.profile(job, meta, producer) == profile
            and r.headers(job) == original and read(job.source) == edited, "changed inputs")
    anchor = load(root, "A", context, before, None)
    require(anchor.seal == seal, "anchor drift")
    limit, mapped = probe.predict(anchor.spans, before, edited)
    require(len(mapped) == changes, "edit count")
    through, active = window(first, keep, limit, len(anchor.index))
    ready = now()
    candidate, joined, stats = probe.anchored.replay(job, plugin, anchor, state, through)
    assembled = now()
    require(len(stats["changes"]) == changes and all(c["index"] in possible
            for c, possible in zip(stats["changes"], mapped.values(), strict=True)), "edit map")
    partial = read(job.out/"poisoned.bin")
    marks = read(job.out/"events.positions", 1 << 24)
    data, gaps, retained = probe.project(anchor, partial, marks, stats, active)
    stats["pool"] = retained
    stats["discarded"] = probe.anchored.tail(anchor, data, stats)
    intervals = probe.compare(anchor, data, gaps, stats)
    require(probe.accepted(stats, intervals), "changed interval or retained function")
    require(job.source.read_bytes() == edited and r.headers(job) == original
            and r.include_paths(job, candidate.deps) == original[0]
            and r.sha_file(plugin) == image, "post-check failed")
    validated = now()
    if not reverse:
        control, assembly = r.ordinary(job)
    receipt = checked(control, assembly, candidate, joined)
    require(load(root, "A", context, before, None).seal == seal, "anchor changed")
    for name in ("events", "events.positions", "poisoned.bin"):
        (job.out/name).unlink()
    return dict(edits=changes, control_first=reverse, through=through, skipped=retained["skipped"],
                retained=retained["compiled"], gaps=sum(intervals["counts"].values()),
                prep_ns=ready-start, replay_ns=assembled-ready, check_ns=validated-assembled,
                total_ns=validated-start, direct_ns=control.elapsed, receipt=receipt)


def run(archive, root, tool, out):
    with s.fixture(archive, root, out) as (work, job, sources, meta, producer):
        original = sources["A"]
        job.write(original)
        start = now()
        profile = r.profile(job, meta, producer)
        inputs = r.headers(job)
        context = digest(canonical(dict(profile=profile, headers=inputs[1])))
        anchor = load(root, "A", context, original, None)
        seal = anchor.seal
        plugin, image, first, keep, witness, pin = prepare(work, job, tool, out, anchor, inputs[0])
        require(job.source.read_bytes() == original and r.headers(job) == inputs, "A drift")
        del anchor
        setup = now()-start
        rows = []
        print("one-time preparation ns", setup, flush=True)
        for n, slot in enumerate(("B", "C"), 1):
            result = one(job, root, root/"A/state.bin", profile, meta, producer, inputs,
                         context, seal, plugin, image, first, keep, original, sources[slot], n, n==2)
            rows.append(result)
            print({k: v for k, v in result.items() if k != "receipt"}, flush=True)
        require(len({row["receipt"]["obj"] for row in rows}) == 2, "same object")
        return dict(format=1, image=image, source=pin, context=context, seal=seal,
                    setup_ns=setup, witness=witness, rows=rows)


def main():
    cli = ArgumentParser(description=__doc__)
    for name in ("archive", "root", "tool", "out"):
        cli.add_argument(name, type=Path)
    a = cli.parse_args()
    os.umask(0o077)
    doc = run(*(getattr(a, k).absolute() for k in ("archive", "root", "tool", "out")))
    with (a.out/"warm.json").open("xb") as fp:
        fp.write(canonical(doc))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        t, lines = exc.__traceback__, []
        while t:
            if Path(t.tb_frame.f_code.co_filename).stem in ("warm", "selective", "probe", "anchored"):
                lines.append(t.tb_lineno)
            t = t.tb_next
        print("declined", type(exc).__name__, lines, file=sys.stderr)
        sys.exit(2)
