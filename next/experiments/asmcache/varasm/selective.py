#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Test preserving the RTL pool when replaying A after both Qt edits."""
from argparse import ArgumentParser
import os
import re
from pathlib import Path
import shutil
import subprocess
from collections import Counter
from contextlib import contextmanager
import sys
from time import monotonic_ns as now

import run_settings as settings
from run_settings import canonical, digest, private, read, require, r, trace
from snapshot import checked, load

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"sections"))
import probe


def select(rows, count, through):
    """Find backend ordinals from a complete trace of A. No knowledge of C."""
    begins = [row[1:3] for row in rows if row[0] == 5]
    ends = [row[1:3] for row in rows if row[0] == 6]
    require(len(begins) == count and begins == ends and
            [r[0] for r in rows if r[0] in (5, 6)] == [5, 6]*count, "assembly boundaries")
    numbers = [fn for fn, _ in begins]
    require(len(set(numbers)) == count and all(trace.NA not in k for k in begins),
            "ambiguous function number")
    ordinal = {key: i for i, key in enumerate(begins, 1)}
    retain = set()
    for t, fn, uid, _, key, detail in rows:
        require(t not in (1, 2, 15, 16), "unsupported partition, static or alias")
        if t in (4, 11, 13):
            require((fn, uid) in ordinal, "unmapped RTL action")
            if t in (4, 11):
                require(detail == 1, "expected shared RTL pool")
            i = ordinal[fn, uid]
            if i > through:
                retain.add(i)
    require(0 <= through < count and retain and (through == 0 or through+1 not in retain),
            "no gap for selective replay")
    return numbers, retain


def policy(mode, rows, base, through):
    """Retain additional contributors using only the sealed pre-edit version."""
    require(mode in ("rtl", "constants", "constants-eh", "section", "entry", "previous"), "unknown mode")
    numbers, keep = select(rows, len(base.index), through)
    if mode != "rtl":
        # Preprocessor and global constants without a current function are
        # emitted by GCC outside these gates. Every such interval must match.
        order = {k:i for i, k in enumerate((r[1:3] for r in rows if r[0] == 5), 1)}
        keep.update(order[r[1:3]] for r in rows
                    if r[0] in trace.TREE and order.get(r[1:3], 0) > through)
        labels = re.compile(rb"^\.LC[0-9]+:", re.M)
        eh = re.compile(rb"^\.LEH[BE][0-9]+:", re.M)
        for i, (a, b) in enumerate(base.index, 1):
            if i <= through:
                continue
            if labels.search(base.assembly, a, b) or (
                    mode in ("constants-eh", "section", "entry", "previous") and eh.search(base.assembly, a, b)):
                keep.add(i)
    while through+1 in keep:
        through += 1
        keep.remove(through)
    require(keep and through < len(numbers), "empty selective interval")
    return numbers, keep, through


def text_after(base, through, keep, *, entry=False):
    """Predict an inherited .text from the next retained entry in sealed A only."""
    selected = set()
    section = re.compile(rb"^[ \t]*\.(text|section|align|type)\b", re.M)
    for i in keep:
        if i-1 <= through or i-1 in keep:
            continue
        start, stop = base.index[i-1]
        # Intervening output may itself establish a new section.
        if not entry and base.index[i-2][1] != start:
            continue
        tag = section.search(base.assembly, start, stop)
        if tag and tag[1] in (b"type", b"align"):
            selected.add(i-1)
    return selected


def previous_text(base, candidates):
    """Confirm text inheritance against the most recent section switch in A."""
    switches = re.compile(rb"^[ \t]*\.(?:section|text|data|bss|previous|subsection|"
                          rb"pushsection|popsection)\b[^\n]*", re.M)
    proven = set()
    cursor = 0
    in_text = False
    for i in sorted(candidates):
        start = base.index[i][0]  # i is the 1-based ordinal *before* the retained frame.
        for row in switches.finditer(base.assembly, cursor, start):
            # A stack operation or an unfamiliar section cancels the prediction.
            in_text = row[0].strip() == b".text"
        if in_text:
            proven.add(i)
        cursor = start
    return proven


def generate(numbers, retain, inherited=frozenset(), *, entry=False):
    """Check *every* function number at the expand gate before skipping it."""
    require(0 < len(numbers) <= trace.CAP and len(set(numbers)) == len(numbers)
            and all(type(v) is int and 0 <= v < trace.NA for v in numbers)
            and all(1 <= i <= len(numbers) for i in retain), "invalid ordinal map")
    plugin = probe.generate("pool", retain).decode()
    if inherited:
        require(all(type(i) is int and i > 0 and i not in retain and i+1 in retain
                    for i in inherited), "invalid text handoff")
        marker = "pool_start = here;" if entry else "if (skip) in_section = nullptr;"
        require(plugin.count(marker) == 1, "ambiguous section reset")
        cases = "\n".join(f"            case {i + int(entry)}:" for i in sorted(inherited))
        if entry:
            # Apply the prediction only at a retained entry. Leave all preceding
            # global emissions under GCC's usual section and independent checks.
            code = marker + """
            switch (index_) {
""" + cases + """
                in_section = text_section;
                break;
            default: break;
            }"""
            plugin = plugin.replace(marker, code)
        else:
            plugin = plugin.replace(marker, """if (skip) {
            switch (index_) {
""" + cases + """
                in_section = text_section;
                break;
            default:
                in_section = nullptr;
            }
        }""")
    marker = "    ++index_;"
    final = "void finish(void *, void *) {"
    require(plugin.count(marker) == plugin.count(final) == 1, "unrecognized plugin")
    data = ",\n".join(",".join(str(n)+"u" for n in numbers[i:i+16])
                       for i in range(0, len(numbers), 16))
    plugin = plugin.replace(marker, marker + """
    static const unsigned order[] = {
""" + data + """
    };
    check(index_ <= sizeof(order)/sizeof(order[0]) && cfun
          && order[index_-1] == (unsigned)current_function_funcdef_no, "function order");""")
    plugin = plugin.replace(final, final + f'\n    check(index_ == {len(numbers)}u, "incomplete order");')
    return plugin.encode()


def build(work, numbers, keep, inherited, *, entry=False):
    folder = work/"selective"
    folder.mkdir()
    raw = generate(numbers, keep, inherited, entry=entry)
    (folder/"delta.cc").write_bytes(raw)
    shutil.copyfile(r.HERE.parent/"functions/build", folder/"build")
    image = folder/"delta.so"
    proc = r.run(["bash", folder/"build", r.TOOL, image], folder)
    require(not proc.returncode and not proc.stderr and image.is_file(), "selective plugin build")
    return image, digest(raw)


def witness(job, tool, output, base, names):
    """Trace A only, before changing the source. Require the sealed assembly."""
    require(r.compiler(tool)["target"] == "x86_64-linux-gnu", "wrong target")
    log = output/"witness.bin"
    asm, deps, diag = settings.compile_one(job, tool, log)
    require(not diag and asm == base.assembly and r.include_paths(job, deps) == names,
            "witness differs from recording")
    data = read(log, trace.LIMIT+1)
    rows = trace.decode(data)
    counts = settings.accounting(rows, asm)
    return rows, dict(events=len(rows), counts=counts, witness=digest(data))


def instrument(tool, log):
    def compile_asm(cmd, cwd):
        require(cmd[0] == r.TOOL and not os.path.lexists(log), "unexpected assembly action")
        return subprocess.run([tool, *cmd[1:]], cwd=cwd,
                              env=dict(r.ENV, IGCC_VARASM_LOG=str(log)),
                              stdin=subprocess.DEVNULL, capture_output=True, timeout=settings.TIMEOUT)
    return compile_asm


def impact(original, replayed):
    """Compare allocation counts and number sequences, independent of declaration UIDs."""
    def counts(rows):
        events = Counter(t for t, *_ in rows)
        labels = [t for t, *_ in rows if t in (3, 4)]
        require(not events[1] and not events[2] and not events[15] and not events[16],
                "unmodeled labels")
        return [events[t] for t in (3, 4, 7, 8, 9, 11, 12, 13, 14)], labels
    a, x = counts(original)
    b, y = counts(replayed)
    return dict(original=a, replay=b, same_kind_sequence=x == y)


def replay(root, work, job, source, profile, tool, out, observe, mode):
    job.write(source["A"])
    names, headers = r.headers(job)
    context = digest(canonical(dict(profile=profile, headers=headers)))
    base = load(root, "A", context, source["A"], None)
    rows, info = witness(job, tool, out, base, names)
    through, mapped = probe.predict(base.spans, source["A"], source["C"])
    require(len(mapped) == 2, "two edits required")
    numbers, keep, through = policy(mode, rows, base, through)
    entry = mode in ("entry", "previous")
    inherited = text_after(base, through, keep, entry=entry) if entry or mode == "section" else set()
    if mode == "previous":
        inherited = previous_text(base, inherited)
    plugin, payload = build(work, numbers, keep, inherited, entry=entry)
    require(job.source.read_bytes() == source["A"] and r.headers(job) == (names, headers),
            "witness input changed")
    job.write(source["C"])
    log = out/"observed.bin"
    callback = instrument(tool, log) if observe else None
    start = now()
    require(r.headers(job) == (names, headers), "dependency change")
    reload = load(root, "A", context, source["A"], None)
    require(reload.seal == base.seal, "anchor changed")
    del reload
    candidate, joined, stats = probe.anchored.replay(job, plugin, base, root/"A/state.bin", through,
                                                       compile_asm=callback)
    replay_ns = now() - start
    effects = impact(rows, trace.load(log)) if observe else None
    require(len(stats["changes"]) == 2 and all(c["index"] in hits
            for c, hits in zip(stats["changes"], mapped.values(), strict=True)), "edit mapping")
    partial = read(job.out/"poisoned.bin")
    marks = read(job.out/"events.positions", 1 << 24)
    data, gaps, retained = probe.project(base, partial, marks, stats, keep)
    stats["pool"] = retained
    stats["discarded"] = probe.anchored.tail(base, data, stats)
    intervals = probe.compare(base, data, gaps, stats)
    control, assembly = r.ordinary(job)
    receipt = checked(control, assembly, candidate, joined)
    require(job.source.read_bytes() == source["C"] and r.headers(job) == (names, headers)
            and r.include_paths(job, control.deps) == names, "inputs changed")
    require(load(root, "A", context, source["A"], None).seal == base.seal, "final anchor changed")
    return dict(format=1, policy=mode, context=context, seal=base.seal, witness=info, profile=profile,
                reader_source=payload, reader=r.sha_file(plugin), receipt=receipt, stats=stats,
                inherited=len(inherited),
                intervals=intervals, direct_ns=control.elapsed, replay_ns=replay_ns,
                effects=effects, accepted=probe.accepted(stats, intervals))


@contextmanager
def fixture(archive, root, out):
    private(root)
    out.mkdir(mode=0o700)
    private(out)
    work = root/"work"
    work.mkdir(mode=0o700)
    try:
        producer = r.build(work)
        r.unpack(work, archive)
        jobs, meta = r.group(work, "lua")
        job, = (x for x in jobs if x.source == work/"ide"/r.INPUT)
        sources = r.versions(job.source.read_bytes())
        require(meta["options"] == settings.OPTIONS and "-O0" in job.flags and
                {k:digest(v) for k, v in sources.items()} == settings.SOURCES, "different workload")
        yield work, job, sources, meta, producer
    finally:
        shutil.rmtree(work)


def run(archive, root, tool, out, observe=False, mode="rtl"):
    with fixture(archive, root, out) as (work, job, sources, meta, producer):
        return replay(root, work, job, sources, r.profile(job, meta, producer), tool, out, observe, mode)


def summary(doc):
    stats, intervals = doc["stats"], doc["intervals"]
    counts = intervals["counts"]
    return dict(policy=doc["policy"], inherited=doc["inherited"], accepted=doc["accepted"], effects=doc["effects"], retained=stats["pool"]["compiled"],
                skipped=stats["pool"]["skipped"], gaps=sum(counts.values()),
                differing_gaps=sum(intervals["differences"].values()),
                differing_bodies=sum(stats["pool"]["differences"].values()),
                tail_equal=stats["discarded"]["equal"], control_equal=True,
                direct_ns=doc["direct_ns"], replay_ns=doc["replay_ns"])


def main():
    cli = ArgumentParser(description=__doc__)
    for name in ("archive", "cache", "tool", "out"):
        cli.add_argument(name, type=Path)
    cli.add_argument("--observe", action="store_true", help="also trace the partial compilation")
    cli.add_argument("--policy", choices=("rtl", "constants", "constants-eh", "section", "entry", "previous"), default="rtl")
    args = cli.parse_args()
    os.umask(0o077)
    out = args.out.absolute()
    doc = run(args.archive.absolute(), args.cache.absolute(), args.tool.absolute(), out, args.observe, args.policy)
    with (out/"result.json").open("xb") as stream:
        stream.write(canonical(doc))
    print(canonical(summary(doc)).decode(), end="")
    return 0 if doc["accepted"] else 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        # Show the failing stage without exporting commands or compiler diagnostics.
        bt = exc.__traceback__
        sites = []
        while bt:
            path = Path(bt.tb_frame.f_code.co_filename)
            if path.parent in (HERE, HERE.parent, HERE.parent/"sections"):
                sites.append(path.stem + "@" + str(bt.tb_lineno))
            bt = bt.tb_next
        print("selective refused", type(exc).__name__, *sites, file=sys.stderr)
        sys.exit(3)
