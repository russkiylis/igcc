#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""One parser parent. Record A with the tracer, then request B and C in new workers."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
import os
from pathlib import Path
import re
import shutil
from struct import Struct
import sys
from time import monotonic_ns as now

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import live
import pipeline
from live import p, canonical, digest, private, r, read, require
from snapshot import save

WORD = Struct("<I")


def generate():
    """A has no selector or edit boundary. Each edited worker loads both at expansion."""
    text = live.generate().decode()

    def change(old, new):
        nonlocal text
        require(text.count(old) == 1, "plugin template")
        text = text.replace(old, new)

    change("""        || !igcc_read_plan(igcc_events_name, through))""", """        || through)""")
    marker = '    state = fopen(igcc_input_name, fresh ? "wbx" : "rb");'
    change(marker, """    if (!fresh) {
        int size = snprintf(marker, sizeof(marker), "%s.through", igcc_events_name);
        if (size < 0 || size >= (int)sizeof(marker)) return false;
        FILE *input = fopen(marker, "rb");
        if (!input) return false;
        bool ok = fread(&through, sizeof(through), 1, input) == 1
                  && fgetc(input) == EOF && !ferror(input);
        if (fclose(input) || !ok || !igcc_read_plan(igcc_events_name, through)) return false;
    }
""" + marker)
    marker = "    ++index_;"
    change(marker, marker + """
    if (!replay) {
        check(cfun, "recording without function");
        const unsigned number = (unsigned)current_function_funcdef_no;
        check(fwrite(&number, sizeof(number), 1, positions) == 1, "recording order");
    }""")
    return text.encode()


class Parser(live.Parser):
    """The parent receives 0. Its children validate a fresh positive limit for every edit."""
    def __init__(self, job, driver, plugin, root, through, *, store=None):
        self.store = store
        super().__init__(job, driver, plugin, root, through, state=store.path if store else None)

    def __enter__(self):
        if self.store is None:
            return super().__enter__()
        import sealed
        return sealed.start(self, self.store)

    def worker(self, cmd, cwd):
        work = self.trial.out
        if (work/"events.first").exists():
            empty = self.store.empty() if self.store else not self.state.exists()
            require(empty and not (work/"events.plan").exists()
                    and not (work/"witness.bin").exists() and read(work/"events.first") == b"A",
                    "recording startup")
            return super().worker(cmd, cwd)
        field = "-fplugin-arg-delta-through="
        require(len(cmd) == len(self.expected) and cmd[:4] == self.expected[:4]
                and self.expected[4] == field+"0" and cmd[5:] == self.expected[5:]
                and re.fullmatch(field+r"[1-9][0-9]{0,5}", cmd[4]), "wrong replay request")
        limit = int(cmd[4][len(field):])
        require(limit < p.s.trace.CAP, "prefix out of range")
        path = work/"events.through"
        word = WORD.pack(limit)
        with path.open("xb") as fp:
            fp.write(word)
        response = super().worker(self.expected, cwd)
        require(read(path, WORD.size+1) == word, "prefix changed")
        path.unlink()
        return response


def order(plan, raw):
    expected = [n for n, _ in list(p.PAIR.iter_unpack(plan))[1:]]
    require(len(raw) == WORD.size*len(expected) and
            all(a == b for a, (b,) in zip(expected, WORD.iter_unpack(raw), strict=True)),
            "expand/assembly order differs")


def assemble(job):
    start = now()
    proc = r.run([r.TOOL, "-c", job.asm, "-o", job.obj], job.cwd)
    require(not proc.returncode and not proc.stdout and not proc.stderr, "assembler")
    product = job.result(0, b"", now()-start).success()
    return product, start, now()


def derive(blobs, original, witness, numbers, fast_scan, drop_reads=False, eh_counter=False):
    start = now()
    if eh_counter:
        import counter
        first, keep, plan, info = counter.derive(blobs, original, witness, numbers,
                                                fast_scan=fast_scan, drop_reads=drop_reads)
    else:
        first, keep, plan, info = p.derive(blobs, original, witness, fast_scan=fast_scan, drop_reads=drop_reads)
        order(plan, numbers)
    return first, keep, plan, info, start, now()


def record(parser, root, original, profile, inputs, source_pin, engine, start, overlap,
           fast_scan, drop_reads, eh_counter, *, stream_first=False):
    job = parser.trial
    work = job.out
    r.reset(job)
    session, extra = nullcontext(), {}
    if stream_first:
        import initial_stream
        require(overlap, "streaming needs concurrent derive")
        session = initial_stream.session(parser.job.asm, job.obj, [r.TOOL], job.cwd)
    token = work/"events.first"
    with token.open("xb") as fp:
        fp.write(b"A")
    ready = now()
    with session as stream:
        parser.worker(parser.expected, job.cwd)
        token.unlink()
        compiled = now()
        if stream:
            stream[0].set()
        state = parser.store.lock() if parser.store else read(parser.state)
        blobs = state, read(job.asm), read(work/"events", 1 << 24)
        witness = read(work/"witness.bin", p.s.trace.LIMIT+1)
        numbers = read(work/"events.positions", p.s.trace.CAP*(8 if eh_counter else 4)+1)
        loaded = now()
        if stream:
            first, keep, plan, info, d0, d1 = derive(blobs, original, witness, numbers, fast_scan,
                                                    drop_reads, eh_counter)
            feed = stream[1].result()
            extra = initial_stream.check(feed, blobs[1], ready, compiled, loaded, d0)
            a0, a1 = feed.begin, feed.end
            product = job.result(0, b"", a1-a0).success()
            feed.data.clear()
        elif overlap:
            with ThreadPoolExecutor(max_workers=1) as executor:
                task = executor.submit(assemble, job)
                first, keep, plan, info, d0, d1 = derive(blobs, original, witness, numbers, fast_scan,
                                                        drop_reads, eh_counter)
                product, a0, a1 = task.result()
        else:
            product, a0, a1 = assemble(job)
            first, keep, plan, info, d0, d1 = derive(blobs, original, witness, numbers, fast_scan,
                                                    drop_reads, eh_counter)
    both = max(0, min(d1, a1)-max(d0, a0))
    for file in (work/"events", work/"events.positions"):
        file.unlink()
    done = now()
    scheduler = done-loaded-(a1-a0)-(d1-d0)+both+extra.get("stream_overlap_ns", 0)
    require(scheduler >= 0, "bad pipeline timing")
    require(r.include_paths(job, product.deps) == inputs[0] and read(job.source) == original
            and r.headers(job) == inputs and r.sha_file(work/"delta.so") == profile["plugin"]
            and r.compiler(parser.driver) == engine, "A drift")
    context = digest(canonical(dict(profile=profile, headers=inputs[1], generated=source_pin,
                                    trace=engine, witness=info["witness"], plan=info["plan"])))
    print("A_assembled_ns", a1-start, "derive_ns", d1-d0, "frames", info["frames"],
          "events", info["events"], flush=True)
    before = now()
    control, ordinary_s = r.ordinary(job)
    after = now()
    seal = save(root, "A", context, original, None, blobs, control, ordinary_s, product)
    p.persist(root/"witness.bin", witness)
    p.persist(root/"selector.bin", plan)
    if eh_counter:
        p.persist(root/"counter.bin", numbers)
        require(read(root/"counter.bin", len(numbers)+1) == numbers, "counter persistence")
    require(read(root/"witness.bin", p.s.trace.LIMIT+1) == witness
            and read(root/"selector.bin", p.PLAN_LIMIT) == plan, "selector persistence")
    parser.pin = None if parser.store else digest(blobs[0])
    prep = p.Prepared(profile, inputs, context, seal, first, keep, plan)
    end = now()
    doc = dict(**info, **extra, context=context, seal=seal, traced=engine, receipt=control.signatures(), fast_scan=fast_scan,
               prep_ns=ready-start, compile_ns=compiled-ready, read_ns=loaded-compiled,
               assemble_ns=a1-a0, derive_ns=d1-d0, check_ns=before-done,
               overlap_ns=both, scheduler_ns=scheduler,
               save_ns=end-after, controls_ns=after-before, total_ns=end-start-(after-before),
               direct_ns=control.elapsed)
    return prep, doc


def run(archive, image, root, rounds, overlap=False, resident=False, fast_scan=False, use_seals=False,
        *, workspace=None, drop_reads=False, eh_counter=False):
    root.mkdir(mode=0o700)
    private(root)
    workspace = root if workspace is None else workspace
    private(workspace)
    work = workspace/"work"
    work.mkdir(mode=0o700)
    try:
        start = now()
        r.unpack(work, archive)
        jobs, meta = r.group(work, "lua")
        job, = (x for x in jobs if x.source == work/"ide"/r.INPUT)
        original = job.source.read_bytes()
        require(meta["options"] == p.s.settings.OPTIONS and "-O0" in job.flags
                and digest(original) == p.s.settings.SOURCES["A"], "different workload")
        job.write(original)
        runtime = work/"runtime"
        (runtime/"A").mkdir(parents=True, mode=0o700)
        fixture_ns = now()-start
        build_start = now()
        storage = nullcontext(None)
        if use_seals:
            import sealed
            storage, resident = sealed.State(), True

        def generator():
            raw = generate()
            if use_seals:
                raw = sealed.generate(raw)
            if eh_counter:
                import counter
                raw = counter.generate(raw)
            return pipeline.instrument(raw) if overlap else raw

        plugin, source, driver, engine = live.build(work, image, generator=generator, traced=True)
        plugin_ns = now()-build_start
        print("engine_and_plugin_ns", plugin_ns, flush=True)
        start = now()
        profile = r.profile(job, meta, plugin)
        inputs = r.headers(job)
        rows = []
        extra = {}
        with storage as store, Parser(job, driver, plugin, runtime, 0, store=store) as parser:
            detail = parser.observe()
            p.report("parser", detail)
            prep, a = record(parser, root, original, profile, inputs, source, engine, start,
                             overlap, fast_scan, drop_reads, eh_counter)
            frozen = None
            if resident:
                freeze_at = now()
                from frozen import Frozen
                frozen = Frozen.open(root, prep, original, store=store)
                a["resident_ns"] = now()-freeze_at
                a["resident_bytes"] = frozen.payload_bytes
                a["save_ns"] += a["resident_ns"]
                a["total_ns"] += a["resident_ns"]
                if store:
                    a["sealed_bytes"] = store.size
            p.report("A", a)
            p.persist(root/"baseline.json", canonical(a))
            sources = r.versions(original)
            require({k:digest(v) for k, v in sources.items()} == p.s.settings.SOURCES, "edit drift")
            for i in range(rounds):
                for j, slot in enumerate(("B", "C") if i % 2 == 0 else ("C", "B")):
                    row = live.one(parser, root, meta, plugin, prep, original, sources[slot],
                                   dict(edits=1 if slot == "B" else 2), True, bool(j), overlap=overlap,
                                   frozen=frozen)
                    require(digest(read(work/"witness.bin", p.s.trace.LIMIT+1)) == a["witness"],
                            "worker changed witness")
                    if eh_counter:
                        require(digest(read(root/"counter.bin", a["counter_bytes"]+1)) == a["counter_receipt"],
                                "counter changed")
                    p.report(slot, row)
                    rows.append(row)
            require(not parser.diagnostics(), "late diagnostic")
            if store:
                audit_at = now()
                store.attest(root/"A/state.bin")
                extra["seal_final_ns"] = now()-audit_at
        require(len({a["receipt"]["obj"], *(x["receipt"]["obj"] for x in rows)}) == 3
                and r.compiler(driver) == engine and r.sha_file(plugin) == profile["plugin"],
                "result drift")
        for n in (1, 2):
            require(len({canonical(x["receipt"]) for x in rows if x["edits"] == n}) == 1,
                    "unstable verification")
        return dict(format=1, overlap=overlap, source=source, image=profile["plugin"], engine=engine, parser=detail,
                    fixture_ns=fixture_ns, engine_and_plugin_ns=plugin_ns, baseline=a, rows=rows, **extra)
    finally:
        shutil.rmtree(work)


def main():
    cli = ArgumentParser(description=__doc__)
    for name in ("archive", "cc1plus", "root"):
        cli.add_argument(name, type=Path)
    cli.add_argument("--rounds", type=int, choices=range(1, 11), default=1)
    cli.add_argument("--overlap", action="store_true", help="allow one concurrent private assembler")
    cli.add_argument("--resident", action="store_true", help="compare all A bytes to a verified memory copy")
    cli.add_argument("--fast-scan", action="store_true", help="search for exact label prefixes first")
    cli.add_argument("--sealed", action="store_true", help="map one immutable Linux memfd, implies --resident")
    cli.add_argument("--drop-reads", action="store_true", help="skip hits of already emitted constants")
    cli.add_argument("--eh-counter", action="store_true", help="advance confirmed DWARF counters on skips")
    a = cli.parse_args()
    os.umask(0o077)
    start = now()
    root = a.root.absolute()
    doc = run(a.archive.absolute(), a.cc1plus.absolute(), root, a.rounds, a.overlap, a.resident,
              a.fast_scan, a.sealed, drop_reads=a.drop_reads, eh_counter=a.eh_counter)
    doc["wall_ns"] = now()-start
    p.persist(root/"combined.json", canonical(doc))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        t, lines = exc.__traceback__, []
        while t:
            name = Path(t.tb_frame.f_code.co_filename).stem
            if name in ("combined", "pipeline", "live", "frozen", "sealed", "counter", "impact",
                        "diagnose", "prepare", "warm", "selective", "snapshot",
                        "run_cache", "driver", "boundary", "probe", "anchored", "check", "run_settings"):
                lines.append(f"{name}:{t.tb_lineno}")
            t = t.tb_next
        print("declined", type(exc).__name__, lines, file=sys.stderr)
        sys.exit(2)
