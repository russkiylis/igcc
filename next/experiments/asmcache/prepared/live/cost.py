#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Measure the cost of replay stages in a fresh process against a trusted A."""
from argparse import ArgumentParser
from dataclasses import replace
import os
from pathlib import Path
import re
import shutil
import sys
from time import monotonic_ns as now

import live
import pipeline
from live import p, canonical, digest, private, r, read, require

HERE = Path(__file__).resolve().parent
COLUMNS = ("frames", "compiler_window_ns", "to_first_expand_ns", "begin_ns", "end_ns",
           "dump_header_ns", "dump_body_ns", "state_read_ns", "boundary_ns",
           "to_checkpoint_ns", "dump_bytes")


def generate(overlap, no_fork, *, stages=False):
    data = p.generate()
    src = (pipeline.instrument(data) if overlap else data).decode()

    def replace(old, new):
        nonlocal src
        require(src.count(old) == 1, "plugin layout")
        src = src.replace(old, new)

    replace("#include <cstdio>", "#include <cstdio>\n#include <time.h>")
    replace("bool rollback;", (HERE/"cost.inc").read_text()+"\nbool rollback;")
    if no_fork:
        # The outer caller rejects the entire process on any error. A temporary
        # assembler result can never replace a control or an accepted output.
        begin = src.index("    FILE *messages = tmpfile();")
        end = src.index("\n}\n", begin)
        require("pid_t pid = fork();" in src[begin:end] and "rollback" in src[begin:end],
                "unexpected rollback")
        src = src[:begin]+"    return true;"+src[end:]
    replace("bool checkpoint() {", """bool checkpoint() {
    igcc_at_cut = igcc_clock() - igcc_started;
    IgccCost measure_boundary(igcc_boundary);""")
    replace("void begin() {", """void begin() {
    if (!index_) igcc_front = igcc_clock() - igcc_started;
    IgccCost measure_begin(igcc_begin);""")
    replace("void end() {", "void end() {\n    IgccCost measure_end(igcc_end);")
    for marker, key in (("dump_function_header(capture, current_function_decl, TDF_NONE);", "header"),
                        ("dump_function_to_file(current_function_decl, capture, TDF_NONE);", "body")):
        replace(marker, "{ IgccCost measured(igcc_"+key+"); "+marker+" }")
    replace("    baseline.resize(current.size);", """    igcc_bytes += size;
    const IgccNs before_read = igcc_clock();
    baseline.resize(current.size);""")
    marker = '    check(fread(baseline.data(), 1, current.size, state) == current.size, "short state");'
    replace(marker, marker+'\n    igcc_state += igcc_clock() - before_read;')
    marker = "    if (!positions) return 1;"
    replace(marker, marker+"""
    int len = snprintf(igcc_metrics_name, sizeof(igcc_metrics_name), "%s.metrics", info->argv[1].value);
    if (len < 0 || len >= (int)sizeof(igcc_metrics_name)) return 1;
    igcc_started = igcc_clock();""")
    marker = '    check(!ferror(events) && !fclose(events) && !fclose(state), "closing files");'
    replace(marker, marker + "\n    if (replay && !ordinary) igcc_measurements();")
    if stages:
        from stages import instrument
        return instrument(src.encode())
    return src.encode()


def metrics(data):
    require(re.fullmatch(rb"[0-9]{1,18}( [0-9]{1,18}){10}\n", data), "metric format")
    row = dict(zip(COLUMNS, map(int, data.split()), strict=True))
    require(0 < row["frames"] <= p.s.trace.CAP and row["dump_bytes"] > 0
            and 0 < row["to_first_expand_ns"] <= row["to_checkpoint_ns"] <= row["compiler_window_ns"]
            and row["begin_ns"] >= sum(row[k] for k in
                                       ("dump_header_ns", "dump_body_ns", "state_read_ns", "boundary_ns"))
            and row["begin_ns"]+row["end_ns"] <= row["compiler_window_ns"], "clock inconsistency")
    return row


class Process:
    def __init__(self, job, root, *, stages=False):
        self.trial = self.job = job
        self.state = root/"A/state.bin"
        self.pin = None
        self.metrics = {}
        self.stages = stages

    def worker(self, cmd, cwd):
        result = r.run(cmd, cwd)
        if result.returncode or result.stderr:
            live.report_failure(result.returncode, result.stderr)
            raise ValueError("experiment refused")
        info = live.diagnose.refusal(read(self.job.out/"events", 1 << 24))
        if info:
            print("continued", info, file=sys.stderr, flush=True)
            raise ValueError("full fallback")
        path = self.job.out/"events.metrics"
        if self.stages:
            from stages import decode
            first, second = read(path, 1024).splitlines(keepends=True)
            self.metrics = metrics(first)
            self.metrics.update(decode(second, self.metrics["to_first_expand_ns"]))
        else:
            self.metrics = metrics(read(path, 512))
        path.unlink()
        return result


def revised(root, prep, sources, controls, fast_scan, expected_witness):
    """Keep the trusted A unchanged. Only the in-memory selection and expected counts vary."""
    original = sources["A"]
    anchor = live.load(root, "A", prep.context, original, None)
    witness = read(root/"witness.bin", p.s.trace.LIMIT+1)
    require(anchor.seal == prep.seal and digest(witness) == expected_witness, "changed A")
    blobs = anchor.state, anchor.assembly, anchor.events
    first, keep, plan, info = p.derive(blobs, original, witness, fast_scan=fast_scan, drop_reads=True)
    adjusted = {}
    for index, control in controls.items():
        limit, mapped = p.probe.predict(anchor.spans, original, sources["B" if index == 1 else "C"])
        stop, active = p.warm.window(first, keep, limit, len(anchor.index))
        require(len(mapped) == index and stop <= control["through"] and len(active) < control["retained"],
                "changed checkpoint or no gain")
        gaps = len(anchor.index)-stop
        adjusted[index] = dict(control, through=stop, gaps=gaps,
                               retained=len(active), skipped=gaps-len(active))
    return replace(prep, first=first, keep=keep, plan=plan), adjusted, info["omitted_reads"]


def run(archive, root, pin, overlap, no_fork, rounds, verify, resident=False, fast_scan=False, stages=False,
        drop_reads=False):
    doc, controls = live.read_report(root, pin)
    work = root/"work"
    work.mkdir(mode=0o700)
    try:
        start = now()
        (work/"delta.cc").write_bytes(generate(overlap, no_fork, stages=stages))
        shutil.copyfile(r.HERE.parent/"functions/build", work/"build")
        plugin = work/"delta.so"
        proc = r.run(["bash", work/"build", r.TOOL, plugin], work)
        require(not proc.returncode and not proc.stderr and plugin.is_file(), "plugin")
        build_ns = now()-start
        r.unpack(work, archive)
        jobs, meta = r.group(work, "lua")
        job, = (x for x in jobs if x.source == work/"ide"/r.INPUT)
        sources = r.versions(job.source.read_bytes())
        require(meta["options"] == p.s.settings.OPTIONS and
                {k:digest(v) for k, v in sources.items()} == p.s.settings.SOURCES, "input")
        start = now()
        prep, _, count = live.restore(root, job, meta, plugin, sources["A"], doc, fast_scan=fast_scan)
        saved_plan, omitted = prep.plan, 0
        if drop_reads:
            prep, controls, omitted = revised(root, prep, sources, controls, fast_scan, doc["baseline"]["witness"])
            print("omitted_reads", omitted, flush=True)
        frozen, resident_ns = None, 0
        if resident:
            freeze_at = now()
            from frozen import Frozen
            frozen = Frozen.open(root, prep, sources["A"])
            resident_ns = now()-freeze_at
            print("resident_ns", resident_ns, "payload_bytes", frozen.payload_bytes, flush=True)
        restore_ns = now()-start
        print("build_ns", build_ns, "restore_ns", restore_ns, flush=True)
        rows = []
        process = Process(job, root, stages=stages)
        for i in range(rounds):
            for j, slot in enumerate(("B", "C") if i % 2 == 0 else ("C", "B")):
                row = live.one(process, root, meta, plugin, prep, sources["A"], sources[slot],
                               controls[1 if slot == "B" else 2], verify, bool(j), overlap=overlap,
                               frozen=frozen, saved_plan=saved_plan)
                require(row["frames"] == count and row["compiler_window_ns"] <= row["compile_ns"],
                        "inconsistent metrics")
                p.report(slot, row)
                rows.append({k:int(v) for k, v in row.items() if type(v) in (int, bool)})
        require(live.read_report(root, pin)[0] == doc, "drift")
        return dict(build_ns=build_ns, restore_ns=restore_ns, overlap=int(overlap), resident_ns=resident_ns,
                    no_fork=int(no_fork), fresh=int(verify), fast_scan=int(fast_scan),
                    stages=int(stages), omitted_reads=omitted, rows=rows)
    finally:
        shutil.rmtree(work)


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    cli.add_argument("root", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("--report-sha256", required=True)
    cli.add_argument("--rounds", type=int, choices=range(1, 11), default=1)
    cli.add_argument("--verify", action="store_true")
    cli.add_argument("--serial", action="store_true")
    cli.add_argument("--resident", action="store_true")
    cli.add_argument("--fast-scan", action="store_true")
    cli.add_argument("--stages", action="store_true", help="sample C++ callbacks, collections and IPA")
    cli.add_argument("--drop-reads", action="store_true", help="test skipping hits of already emitted constants")
    cli.add_argument("--no-fork", action="store_true",
                     help="discard the whole compile on any late refusal")
    a = cli.parse_args()
    os.umask(0o077)
    out = a.out.absolute()
    out.mkdir(mode=0o700)
    private(out)
    doc = run(a.archive.absolute(), a.root.absolute(), a.report_sha256, not a.serial,
              a.no_fork, a.rounds, a.verify, a.resident, a.fast_scan, a.stages, a.drop_reads)
    p.persist(out/"cost.json", canonical(doc))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        t, lines = exc.__traceback__, []
        while t:
            name = Path(t.tb_frame.f_code.co_filename).stem
            if name in ("cost", "stages", "live", "pipeline", "driver", "anchored", "probe", "boundary"):
                lines.append(f"{name}:{t.tb_lineno}")
            t = t.tb_next
        print("declined", type(exc).__name__, lines, file=sys.stderr)
        sys.exit(2)
