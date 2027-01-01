#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""One traced recording of A and checked selective replay of two independent edits."""
from argparse import ArgumentParser
from dataclasses import dataclass
import os
from pathlib import Path
import shutil
from struct import Struct
import sys
from time import monotonic_ns as now
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"varasm"))
import warm
from warm import s, canonical, checked, digest, load, probe, r, read, require
from snapshot import inspect, private, save

PAIR = Struct("<II")
MAGIC = 0x31504749  # IGP1
PLAN_LIMIT = PAIR.size * (s.trace.CAP + 1) + 1


def encode(numbers, keep, inherited):
    """Translate 1-based ordinal sets into data. Do not compile case labels for A."""
    require(0 < len(numbers) <= s.trace.CAP and len(set(numbers)) == len(numbers)
            and all(type(n) is int and 0 <= n < s.trace.NA for n in numbers), "bad order")
    require(keep and len(keep) < len(numbers)
            and all(type(i) is int and 1 <= i <= len(numbers) for i in keep), "bad retention")
    require(all(type(i) is int and i > 0 and i not in keep and i+1 in keep
                for i in inherited), "bad section handoff")
    table = bytearray(PAIR.pack(MAGIC, len(numbers)))
    for i, number in enumerate(numbers, 1):
        action = 2 if i-1 in inherited else int(i in keep)
        table.extend(PAIR.pack(number, action))
    return bytes(table)


def generate():
    """Use the same plugin image to record and replay any eligible A."""
    source = probe.generate("pool", {1}).decode()

    def swap(old, new):
        nonlocal source
        require(source.count(old) == 1, "ambiguous plugin template")
        source = source.replace(old, new)

    marker = "long pool_start = -1;"
    swap(marker, marker + "\n" + (HERE/"selector.inc").read_text())
    marker = "    ++index_;"
    swap(marker, marker + """
    if (replay)
        check(index_ <= igcc_selection.size() && cfun
              && igcc_selection[index_ - 1].number == (unsigned)current_function_funcdef_no,
              "function order");""")
    swap("""        switch (index_) {
        case 1:
            pool_start = here;
            return;
        default: break;
        }""", """        const unsigned action = igcc_selection[index_ - 1].action;
        if (action) {
            pool_start = here;
            if (action == 2) in_section = text_section;
            return;
        }""")
    marker = "    if (replay && !ordinary) {"
    swap(marker, marker + '\n        check(index_ == igcc_selection.size(), "incomplete order");')
    marker = '    if (!replay && strcmp(info->argv[0].key, "record")) return 1;'
    swap(marker, marker + """
    if (replay && (!rollback || !igcc_read_plan(info->argv[1].value, through))) return 1;""")
    return source.encode()


def build(work):
    raw = generate()
    (work/"delta.cc").write_bytes(raw)
    shutil.copyfile(r.HERE.parent/"functions/build", work/"build")
    plugin = work/"delta.so"
    p = r.run(["bash", work/"build", r.TOOL, plugin], work)
    require(p.returncode == 0 and not p.stderr and plugin.is_file(), "plugin build")
    return plugin, digest(raw)


def persist(file, blob):
    with file.open("xb") as fp:
        fp.write(blob)
        fp.flush()
        os.fsync(fp.fileno())


def capture(job, plugin, tool, work):
    """One compiler invocation produces states, ranges, whole assembly and varasm events."""
    r.reset(job)
    folder = work/"record"
    folder.mkdir(mode=0o700)
    state, events, witness = (folder/n for n in ("state", "events", "witness"))
    cmd = job.command(r.TOOL, assembly=True)
    cmd[1:1] = [f"-fplugin={plugin}", f"-fplugin-arg-delta-record={state}",
                f"-fplugin-arg-delta-events={events}"]
    start = now()
    p = s.instrument(tool, witness)(cmd, job.cwd)
    compiled = now()
    require(not p.returncode and not p.stderr and not p.stdout and job.dep.is_file(),
            "simultaneous recording failed")
    blobs = read(state), read(job.asm), read(events, 1 << 24)
    trace = read(witness, s.trace.LIMIT+1)
    loaded = now()
    p = r.run([r.TOOL, "-c", job.asm, "-o", job.obj], job.cwd)
    end = now()
    require(not p.returncode and not p.stdout and not p.stderr, "assembly failed")
    product = job.result(0, b"", end-start).success()
    times = dict(compile_ns=compiled-start, read_ns=loaded-compiled, assemble_ns=end-loaded)
    return product, blobs, trace, times


def derive(blobs, original, witness, *, fast_scan=False, drop_reads=False):
    """No edits or edit positions are available when deciding what to retain."""
    index, _ = inspect(blobs, original)
    base = SimpleNamespace(index=index, assembly=blobs[1])
    rows = s.trace.decode(witness)
    if fast_scan:
        from scan import select
        counts, numbers, keep, first, inherited = select(rows, base)
    else:
        counts = s.settings.accounting(rows, base.assembly)
        numbers, keep, first = s.policy("previous", rows, base, 0)
        inherited = s.previous_text(base, s.text_after(base, first, keep, entry=True))
    extra = {}
    if drop_reads:
        from impact import reduce
        first, keep, inherited, omitted = reduce(base, rows, first, keep, fast_scan=fast_scan)
        extra["omitted_reads"] = omitted
    plan = encode(numbers, keep, inherited)
    summary = dict(frames=len(numbers), retained=len(keep), inherited=len(inherited), first=first,
                   events=len(rows), counts=counts, witness=digest(witness), plan=digest(plan), **extra)
    return first, keep, plan, summary


@dataclass(frozen=True)
class Prepared:
    profile: dict
    inputs: tuple
    context: str
    seal: str
    first: int
    keep: set
    plan: bytes


def record(job, root, plugin, plugin_source, tool, meta, original, *, fast_scan=False):
    job.write(original)
    start = now()
    traced = r.compiler(tool)
    require(traced["target"] == "x86_64-linux-gnu", "traced target")
    profile = r.profile(job, meta, plugin)
    inputs = r.headers(job)
    ready = now()
    product, blobs, witness, times = capture(job, plugin, tool, job.out)
    captured = now()
    first, keep, plan, info = derive(blobs, original, witness, fast_scan=fast_scan)
    derived = now()
    require(r.include_paths(job, product.deps) == inputs[0] and read(job.source) == original
            and r.headers(job) == inputs and r.sha_file(plugin) == profile["plugin"]
            and r.compiler(tool) == traced, "A changed")
    context = digest(canonical(dict(profile=profile, headers=inputs[1], generated=plugin_source,
                                    trace=traced, witness=info["witness"], plan=info["plan"])))
    # Both oracle compiler invocations are lab controls, never inputs to the selector.
    before_controls = now()
    control, ordinary_s = r.ordinary(job)
    after_controls = now()
    seal = save(root, "A", context, original, None, blobs, control, ordinary_s, product)
    persist(root/"witness.bin", witness)
    persist(root/"selector.bin", plan)
    require(read(root/"witness.bin", s.trace.LIMIT+1) == witness
            and read(root/"selector.bin", PLAN_LIMIT) == plan, "unsealed selection")
    prep = Prepared(profile, inputs, context, seal, first, keep, plan)
    end = now()
    times.update(prep_ns=ready-start, capture_ns=captured-ready, derive_ns=derived-captured,
                 check_ns=before_controls-derived, save_ns=end-after_controls,
                 total_ns=(before_controls-start)+(end-after_controls),
                 controls_ns=after_controls-before_controls, direct_ns=control.elapsed)
    return prep, dict(**times, **info, context=context, seal=seal, traced=traced,
                      fast_scan=fast_scan, receipt=control.signatures())


def replay(job, root, plugin, meta, prep, original, edited, changes, reverse):
    job.write(edited)
    if reverse:
        control, ordinary_s = r.ordinary(job)
    start = now()
    require(r.profile(job, meta, plugin) == prep.profile and r.headers(job) == prep.inputs
            and read(job.source) == edited, "changed inputs")
    anchor = load(root, "A", prep.context, original, None)
    require(anchor.seal == prep.seal and read(root/"selector.bin", PLAN_LIMIT) == prep.plan,
            "recording changed")
    # Pass the tested bytes to the C++ reader, never an arbitrary supplied map.
    path = job.out/"events.plan"
    with path.open("xb") as fp:
        fp.write(prep.plan)
    require(read(path, PLAN_LIMIT) == prep.plan, "selection copy")
    limit, mapped = probe.predict(anchor.spans, original, edited)
    require(len(mapped) == changes, "edit count")
    through, active = warm.window(prep.first, prep.keep, limit, len(anchor.index))
    ready = now()
    candidate, joined, stats = probe.anchored.replay(job, plugin, anchor, root/"A/state.bin", through)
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
    require(read(job.source) == edited and r.headers(job) == prep.inputs
            and r.include_paths(job, candidate.deps) == prep.inputs[0]
            and r.sha_file(plugin) == prep.profile["plugin"] and read(path, PLAN_LIMIT) == prep.plan
            and read(root/"selector.bin", PLAN_LIMIT) == prep.plan, "post-check failed")
    del anchor
    require(load(root, "A", prep.context, original, None).seal == prep.seal, "A changed")
    for name in ("events", "events.plan", "events.positions", "poisoned.bin"):
        (job.out/name).unlink()
    validated = now()
    if not reverse:
        control, ordinary_s = r.ordinary(job)
    receipt = checked(control, ordinary_s, candidate, joined)
    return dict(edits=changes, control_first=reverse, through=through, skipped=retained["skipped"],
                retained=retained["compiled"], gaps=sum(intervals["counts"].values()),
                prep_ns=ready-start, replay_ns=assembled-ready, check_ns=validated-assembled,
                compile_ns=stats["compile_ns"], assemble_ns=stats["assemble_ns"],
                join_ns=stats["prepare_ns"], total_ns=validated-start, direct_ns=control.elapsed,
                receipt=receipt)


def report(label, row):
    print(label, " ".join(f"{key}={value}" for key, value in row.items()
                         if type(value) in (int, bool)), flush=True)


def run(archive, tool, root, rounds, fast_scan=False):
    root.mkdir(mode=0o700)
    private(root)
    work = root/"work"
    work.mkdir(mode=0o700)
    try:
        start = now()
        plugin, source_pin = build(work)
        build_ns = now()-start
        print("plugin_ns", build_ns, flush=True)
        r.unpack(work, archive)
        jobs, meta = r.group(work, "lua")
        job, = (x for x in jobs if x.source == work/"ide"/r.INPUT)
        original = job.source.read_bytes()
        require(meta["options"] == s.settings.OPTIONS and "-O0" in job.flags
                and digest(original) == s.settings.SOURCES["A"], "different workload")
        prep, baseline = record(job, root, plugin, source_pin, tool, meta, original, fast_scan=fast_scan)
        report("A", baseline)
        persist(root/"baseline.json", canonical(baseline))
        sources = r.versions(original)
        require({k:digest(v) for k, v in sources.items()} == s.settings.SOURCES, "unexpected edits")
        rows = []
        for i in range(rounds):
            for j, slot in enumerate(("B", "C") if i % 2 == 0 else ("C", "B")):
                result = replay(job, root, plugin, meta, prep, original, sources[slot],
                                1 if slot == "B" else 2, bool(j))
                report(slot, result)
                rows.append(result)
        require(len({baseline["receipt"]["obj"], *(x["receipt"]["obj"] for x in rows)}) == 3,
                "unexpected object reuse")
        for n in (1, 2):
            require(len({canonical(x["receipt"]) for x in rows if x["edits"] == n}) == 1,
                    "unstable result")
        return dict(format=1, plugin_ns=build_ns, source=source_pin, image=prep.profile["plugin"],
                    baseline=baseline, rows=rows)
    finally:
        shutil.rmtree(work)


def main():
    cli = ArgumentParser(description=__doc__)
    for name in ("archive", "tool", "root"):
        cli.add_argument(name, type=Path)
    cli.add_argument("--rounds", type=int, choices=range(1, 11), default=1)
    cli.add_argument("--fast-scan", action="store_true", help="search for exact label prefixes first")
    a = cli.parse_args()
    os.umask(0o077)
    start = now()
    root = a.root.absolute()
    doc = run(a.archive.absolute(), a.tool.absolute(), root, a.rounds, a.fast_scan)
    doc["wall_ns"] = now()-start
    persist(root/"prepared.json", canonical(doc))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        t, lines = exc.__traceback__, []
        while t:
            name = Path(t.tb_frame.f_code.co_filename).stem
            if name in ("prepare", "warm", "selective", "snapshot", "run_cache",
                        "boundary", "probe", "anchored", "check", "run_settings"):
                lines.append(f"{name}:{t.tb_lineno}")
            t = t.tb_next
        print("declined", type(exc).__name__, lines, file=sys.stderr)
        sys.exit(2)
