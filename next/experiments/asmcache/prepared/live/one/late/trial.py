#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""One post-IPA checkpoint. Always run fresh controls. Experimental failure runs ordinary GCC."""
from argparse import ArgumentParser
import os
from pathlib import Path
import shutil
import sys
from time import monotonic_ns as now

from session import Parser, Catalog, c, p, r, live, build, digest, read, require
from frozen import Frozen
import refusal
from refusal import Stage


def locations(exc):
    frame, result = exc.__traceback__, []
    while frame:
        name = Path(frame.tb_frame.f_code.co_filename).stem
        if name in ("trial", "smoke", "session", "late_source", "nested", "combined", "counter", "impact",
                    "bool_source", "bool_cases", "bool_catalog", "batch", "parallel_checks", "overlap_setup",
                    "initial_stream", "single", "resident",
                    "driver", "live", "frozen", "pipeline", "probe", "anchored", "prepare",
                    "semantic", "tokens", "snapshot", "boundary", "run_cache", "ranges"):
            result.append(f"{name}:{frame.tb_lineno}")
        frame = frame.tb_next
    return result


def rebuild(job, source):
    """Discard partial results and return the complete object and assembly."""
    r.reset(job)
    job.write(source)
    control, assembly = r.ordinary(job)
    require(read(job.source) == source and r.include_paths(job, control.deps) == r.headers(job)[0]
            and assembly and b"incomplete igcc experiment output" not in assembly, "bad fallback")
    return control, assembly


def ordinary(job, source):
    """Keep only summary numbers and assembly for the refusal analysis."""
    start = now()
    control, assembly = rebuild(job, source)
    return dict(direct_ns=control.elapsed, fallback_check_ns=now()-start-control.elapsed,
                object_bytes=len(control.obj), asm_bytes=len(assembly)), assembly


def run(archive, image, root, rounds, drop_reads, eh_counter, prefix_probe=False, *, workspace=None,
        bool_line=None, parallel=False, parallel_setup=False, stream_first=False, bool_count=1,
        shared_header=False, parent_memory=False):
    require(not parallel_setup or prefix_probe, "a second parser requires --prefix-probe")
    require(not shared_header or (prefix_probe and not parallel_setup), "shared header schedule")
    require(not parent_memory or prefix_probe, "memory comparison requires saved headers")
    require(type(bool_count) is int and (bool_count == 1 or (2 <= bool_count <= 15
            and bool_line is not None and parallel)), "batch requires --bool-line and --parallel-checks")
    root.mkdir(mode=0o700)
    p.private(root)
    workspace = root if workspace is None else workspace
    p.private(workspace)
    work = workspace/"work"
    work.mkdir(mode=0o700)
    first = now()
    try:
        r.unpack(work, archive)
        jobs, meta = r.group(work, "lua")
        job, = (j for j in jobs if j.source == work/"ide"/r.INPUT)
        original = job.source.read_bytes()
        sources = r.versions(original)
        require(meta["options"] == p.s.settings.OPTIONS and "-O0" in job.flags
                and {k:digest(v) for k, v in sources.items()} == p.s.settings.SOURCES, "different workload")
        table, extension = Catalog, {}
        if stream_first:
            extension["stream_first"] = True
        if bool_count > 1:
            import batch
            sources = batch.versions(sources, bool_line, bool_count)
            table = batch.catalog(bool_count)
            extension.update(boolean_line=bool_line, boolean_count=bool_count)
        elif bool_line is not None:
            import bool_cases, bool_catalog
            sources = bool_cases.versions(sources, bool_line)
            table = bool_catalog.Catalog
            extension["boolean_line"] = bool_line
        job.write(original)
        runtime = work/"runtime"
        (runtime/"A").mkdir(parents=True, mode=0o700)
        stage = now()
        active, rows = "A", []
        phase, parser, frozen = Stage.BUILD, None, None
        try:
            factory, constructor = build, Parser
            if prefix_probe:
                import nested
                factory, constructor = nested.build, nested.Parser
            if parallel_setup:
                import overlap_setup
                constructor = overlap_setup.Parser
            if shared_header:
                import single
                factory, constructor = single.build, single.Parser
                extension["shared_header"] = True
            replay = live.one
            if parallel:
                import parallel_checks
                constructor = parallel_checks.checked_parser(constructor)
                replay = parallel_checks.one
                if bool_count > 1:
                    from functools import partial
                    replay = partial(replay, grouped=True)
                extension["parallel_checks"] = True
            plugin, source, driver, engine = factory(work, image, eh_counter, bool_calls=bool_line is not None)
            plugin_ns = now()-stage
            print("engine_and_plugin_ns", plugin_ns, flush=True)
            start = now()
            phase = Stage.INPUT
            profile = r.profile(job, meta, plugin)
            inputs = r.headers(job)
            phase = Stage.CHECKPOINT
            with constructor(job, driver, plugin, runtime) as parser:
                detail = parser.observe()
                if parent_memory:
                    import resident
                    detail.update(resident.sample(parser, shared_header))
                p.report("parent", detail)
                phase = Stage.RECORD
                prep, a = c.record(parser, root, original, profile, inputs, source, engine, start,
                                   True, True, drop_reads, eh_counter, stream_first=stream_first)
                take = now()
                phase = Stage.SNAPSHOT
                frozen = Frozen.open(root, prep, original)
                a["resident_ns"] = now()-take
                a["resident_bytes"] = frozen.payload_bytes
                catalog_at = now()
                phase = Stage.CATALOG
                catalog = table.load(work, original, frozen.anchor.index)
                parser.catalog = catalog
                detail.update(candidates=catalog.total, allowed=len(catalog.allowed),
                              foreign=catalog.copied, derived=catalog.derived)
                if bool_line is not None:
                    detail["boolean_sites"] = sum(f.code == "eq_call" for f, _ in catalog.allowed.values())
                a["catalog_ns"] = now()-catalog_at
                a["save_ns"] += a["resident_ns"]+a["catalog_ns"]
                a["total_ns"] += a["resident_ns"]+a["catalog_ns"]
                p.report("catalog", detail)
                p.report("A", a)
                p.persist(root/"baseline.json", c.canonical(a))
                for i in range(rounds):
                    for j, active in enumerate(("B", "C") if i % 2 == 0 else ("C", "B")):
                        phase = parser.decline_phase = Stage.EDIT
                        parser.decline_info = {}
                        row = replay(parser, root, meta, plugin, prep, original, sources[active],
                                     dict(edits=bool_count if active == "B" else bool_count+1), True, bool(j),
                                     overlap=True, frozen=frozen)
                        phase = Stage.RECEIPT
                        require(row["sites"] == row["edits"] and digest(read(
                                work/"witness.bin", p.s.trace.LIMIT+1)) == a["witness"], "edited witness")
                        if eh_counter:
                            require(digest(read(root/"counter.bin", a["counter_bytes"]+1)) ==
                                    a["counter_receipt"], "changed counters")
                        p.report(active, row)
                        rows.append(row)
                phase = Stage.CLOSE
                require(not parser.diagnostics(), "late diagnostic")
            phase = Stage.RECEIPT
            require(len({a["receipt"]["obj"], *(x["receipt"]["obj"] for x in rows)}) == 3
                    and r.compiler(driver) == engine and r.sha_file(plugin) == profile["plugin"],
                    "result drift")
            for n in (bool_count, bool_count+1):
                require(len({c.canonical(x["receipt"]) for x in rows if x["edits"] == n}) == 1,
                        "unstable verification")
            return dict(format=1, post_ipa=True, prefix_probe=prefix_probe, overlap=True,
                        source=source, image=profile["plugin"],
                        engine=engine, parser=detail, fixture_ns=stage-first,
                        engine_and_plugin_ns=plugin_ns, baseline=a, rows=rows, **extension)
        except Exception as exc:
            print("declined", type(exc).__name__, locations(exc), file=sys.stderr, flush=True)
            failed = now()
            decline = dict(format=1, accepted=0, revision="ABC".index(active),
                           validated_edits=len(rows), elapsed_to_refusal_ns=failed-stage,
                           **refusal.summary(exc, phase, parser))
            try:
                fallback, ordinary_s = ordinary(job, sources[active])
            except Exception:
                # A failed ordinary control is never a successful fallback.
                decline.update(fallback_ok=0, fallback_elapsed_ns=now()-failed)
                p.persist(root/"declined.json", c.canonical(decline))
                p.report("failed_fallback", decline)
                raise
            decline.update(fallback_ok=1, **fallback)
            if active != "A" and frozen is not None:
                decline.update(refusal.ordinary(frozen.anchor, ordinary_s))
            p.report("fallback", decline)
            p.persist(root/"declined.json", c.canonical(decline))
            return None
    finally:
        shutil.rmtree(work)


def main():
    cli = ArgumentParser(description=__doc__)
    for name in ("archive", "cc1plus", "root"):
        cli.add_argument(name, type=Path)
    cli.add_argument("--rounds", type=int, choices=range(1, 11), default=1)
    cli.add_argument("--drop-reads", action="store_true")
    cli.add_argument("--eh-counter", action="store_true")
    cli.add_argument("--prefix-probe", action="store_true", help="use a matching saved parser for edit probes")
    cli.add_argument("--bool-line", type=int, help="replace one exact equality, then add the loop edit")
    cli.add_argument("--bool-count", type=int, choices=range(1, 16), default=1,
                     help="consecutive comparisons in one function, requires --bool-line and --parallel-checks")
    cli.add_argument("--parallel-checks", action="store_true", help="overlap full checks with the probe")
    cli.add_argument("--parallel-setup", action="store_true", help="start the second parser during analysis")
    cli.add_argument("--stream-first", action="store_true", help="assemble A while GCC writes its private .s")
    cli.add_argument("--shared-header", action="store_true", help="reuse one header parent for both roles")
    cli.add_argument("--parent-memory", action="store_true", help="sample stopped compiler processes before A")
    a = cli.parse_args()
    os.umask(0o077)
    start = now()
    root = a.root.absolute()
    doc = run(a.archive.absolute(), a.cc1plus.absolute(), root, a.rounds, a.drop_reads, a.eh_counter,
              a.prefix_probe or a.shared_header, bool_line=a.bool_line, parallel=a.parallel_checks,
              parallel_setup=a.parallel_setup, stream_first=a.stream_first, bool_count=a.bool_count,
              shared_header=a.shared_header, parent_memory=a.parent_memory)
    if doc is None:
        sys.exit(2)
    doc["wall_ns"] = now()-start
    p.persist(root/"late.json", c.canonical(doc))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("failed", type(exc).__name__, locations(exc), file=sys.stderr)
        sys.exit(2)
