#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Short private trials. One positive replay, four known stale-caller cases forced to GCC."""
from argparse import ArgumentParser
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from trial import locations, ordinary
from session import Parser, Catalog, c, p, r, live, build, read, require
from driver import Job
from snapshot import checked, inspect

KINDS = ("ordinary", "constexpr", "lambda", "forced", "attribute")


def pair(kind):
    headers = {
        "ordinary":"int allowed",
        "constexpr":"constexpr int allowed",
        "lambda":"constexpr auto allowed = []",
        "forced":"inline __attribute__((always_inline)) int allowed",
        "attribute":"[[gnu::always_inline]] inline int allowed",
    }
    text = """constexpr int limit(int x) { return x; }
int sentinel(int x) { return x < 0; }
"""+headers[kind]+"""(int left, int right) {
    int count = 0;
    for (int i = left; i <= limit(right); ++i)
        ++count;
    return count;
}"""+(";" if kind == "lambda" else "")+"""
int untouched(int x) { return x+1; }
int final_check(int x) { return x >= 2; }
int (*volatile indirect)(int, int) = +allowed;
int main(int argc, char **) {
    """+("constexpr" if kind in ("constexpr", "lambda") else "const")+""" int selected = allowed(5, 5) ? 27 : 13;
    return indirect(argc, argc + 1) ? selected : 1;
}
"""
    return text.encode(), text.replace("i <= limit", "i < limit").encode()


def execute(job, blob, expected):
    obj = job.out/"checked.o"
    obj.write_bytes(blob)
    program = job.out/"example"
    proc = r.run([r.TOOL, obj, "-o", program], job.cwd)
    require(not proc.returncode and not proc.stdout and not proc.stderr, "link")
    proc = r.run([program], job.cwd)
    require(proc.returncode == expected and not proc.stdout and not proc.stderr, "wrong executable")
    obj.unlink()
    program.unlink()


def case(work, image, kind, eh_counter, prefix_probe, bool_calls=False, parallel_setup=False,
         bool_batch=False, shared_header=False):
    factory, constructor = build, Parser
    if prefix_probe:
        import nested
        factory, constructor = nested.build, nested.Parser
    if parallel_setup:
        import overlap_setup
        require(prefix_probe, "a second parser requires --prefix-probe")
        constructor = overlap_setup.Parser
    if shared_header:
        import single
        require(prefix_probe and not parallel_setup, "shared header schedule")
        factory, constructor = single.build, single.Parser
    plugin, _, driver, _ = factory(work, image, eh_counter, bool_calls=bool_calls or bool_batch)
    source, table = pair, Catalog
    if bool_batch:
        import batch
        source, table = batch.pair, batch.catalog(batch.SAMPLE)
    elif bool_calls:
        import bool_cases, bool_catalog
        source, table = bool_cases.pair, bool_catalog.Catalog
    before, after = source(kind)
    prefix = b'#include "common.h"\n'
    if prefix_probe:
        (work/"common.h").write_text("struct Included { int value; };\n")
        before, after = prefix+before, prefix+after
    job = Job(work, work/"settings.cpp", work, ["-std=gnu++20", "-O0", "-g0"], len(prefix) if prefix_probe else 1)
    job.write(before)
    runtime = work/"runtime"
    (runtime/"A").mkdir(parents=True, mode=0o700)
    with constructor(job, driver, plugin, runtime) as parser:
        parser.observe()
        (work/"events.first").write_bytes(b"A")
        parser.worker(parser.expected, job.cwd)
        (work/"events.first").unlink()
        assembly = read(job.asm)
        index, spans = inspect((read(parser.state), assembly, read(work/"events")), before)
        base = SimpleNamespace(index=index, assembly=assembly)
        parser.catalog = table.load(work, before, index)
        raw = read(work/"events.positions")
        for name in ("events", "events.positions"):
            (work/name).unlink()
        recorded, _, _ = c.assemble(job)
        checked(*r.ordinary(job), recorded, assembly)
        execute(job, recorded.obj, 27)
        if kind == "overload":
            # A is eligible. Only an actual parse of B can show that the
            # rewritten call was replaced with a different function.
            expected = batch.SAMPLE if bool_batch else 1
            require(len(parser.catalog.select(after, len(index))) == expected, "missing original call")
            job.write(after)
            try:
                parser.prepare(len(index))
            except ValueError:
                require((work/"result").is_file() and (work/"result").stat().st_size == 0,
                        "unexpected reason for refusing the overload")
                _, direct = ordinary(job, after)
                execute(job, direct.obj, 27)
                return 0
            raise ValueError("accepted independent inequality overload")
        if kind not in ("ordinary", "equal", "standard", "batch"):
            try:
                parser.catalog.select(after, len(index))
            except ValueError:
                _, direct = ordinary(job, after)
                execute(job, direct.obj, 13)
                return 0
            raise ValueError("stale-caller guard failed")
        through, mapped = p.probe.predict(spans, before, after)
        if bool_batch:
            mapped, frames = parser.catalog.group(after, through, mapped)
            require(len(frames) == 1, "one original body")
        keep = set(range(through+2, len(index)+1))
        require(keep, "short fixture")
        numbers = [v[0] for v in (p.PAIR if eh_counter else c.WORD).iter_unpack(raw)]
        require(len(numbers) == len(index), "number count")
        inherit = p.s.previous_text(base, p.s.text_after(base, through, keep, entry=True))
        plan = p.encode(numbers, keep, inherit)
        if eh_counter:
            import counter
            import impact
            sites, _, bad = impact.labels(base)
            require(not bad, "unexpected exception layout")
            plan = counter.table(plan, raw, sites)
        (work/"events.plan").write_bytes(plan)
        job.write(after)
        product, joined, stats = p.probe.anchored.replay(job, plugin, base, parser.state, through,
                                                        compile_asm=parser.worker)
        verified = live.validate(base, read(work/"poisoned.bin"), read(work/"events.positions"),
                                 stats, keep, mapped)
        require(verified["skipped"] == 1 and not parser.diagnostics(), "missing skip")
        checked(*r.ordinary(job), product, joined)
        execute(job, product.obj, 13)
        return 1


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("cc1plus", type=Path)
    cli.add_argument("root", type=Path)
    cli.add_argument("--eh-counter", action="store_true")
    cli.add_argument("--prefix-probe", action="store_true")
    booleans = cli.add_mutually_exclusive_group()
    booleans.add_argument("--bool-calls", action="store_true", help="exercise guarded equality rewrites")
    booleans.add_argument("--bool-batch", action="store_true", help="eight edits inside one function")
    cli.add_argument("--parallel-setup", action="store_true", help="start the second parser during analysis")
    cli.add_argument("--shared-header", action="store_true", help="reuse one header parent for both roles")
    a = cli.parse_args()
    os.umask(0o077)
    root = a.root.absolute()
    with TemporaryDirectory(prefix="late-", dir=root) as where:
        cases = KINDS
        if a.bool_batch:
            import batch
            cases = batch.KINDS
        elif a.bool_calls:
            import bool_cases
            cases = bool_cases.KINDS
        for i, kind in enumerate(cases):
            folder = Path(where)/str(i)
            folder.mkdir(mode=0o700)
            accepted = case(folder, a.cc1plus.absolute(), kind, a.eh_counter, a.prefix_probe or a.shared_header,
                            a.bool_calls, a.parallel_setup, a.bool_batch, a.shared_header)
            print("case", i, "replayed", accepted, "ordinary", 1-accepted, flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("declined", type(exc).__name__, locations(exc), file=sys.stderr)
        sys.exit(2)
