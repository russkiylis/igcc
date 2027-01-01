#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Combine a lab6 parser parent and selective backend replay in its disposable workers."""
from argparse import ArgumentParser
from dataclasses import replace
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import sys
from time import monotonic_ns as now
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import prepare as p
from prepare import canonical, checked, digest, load, private, probe, r, read, require, warm
from driver import Parent
from snapshot import receipt_ok, sha
import diagnose


def generate():
    """Private sibling-only plugin. The original recorder remains unchanged."""
    raw = p.generate().decode()
    first = "    if (replay && (!rollback || !igcc_read_plan("
    last = "    register_callback(info->base_name, PLUGIN_OVERRIDE_GATE,"
    begin = "void begin() {"
    finish = "void finish(void *, void *) {"
    require(all(raw.count(m) == 1 for m in (first, last, begin, finish)), "plugin layout")
    i, j = raw.index(first), raw.index(last)
    require(i < j and raw[i:j].count("fopen(") == 3, "plugin descriptors")
    raw = raw[:i] + """    if (!replay || !rollback ||
        !igcc_latch(info->argv[0].value, info->argv[1].value)) return 1;
""" + raw[j:]
    raw = raw.replace(begin, (HERE/"worker.inc").read_text() + "\n" + begin + """
    if (!index_) {
        bool fresh = false;
        check(igcc_open_worker(fresh), "invalid worker");
        if (fresh) replay = rollback = allow_continue = false;
    }""")
    gate = "    if (replay)\n        check(index_ <= igcc_selection.size()"
    require(raw.count(gate) == 1, "changed function gate")
    raw = raw.replace(gate, gate.replace("if (replay)", "if (replay || !igcc_selection.empty())"))
    return raw.replace(finish, finish + """
    check(state && events && positions && index_, "missing expansion");""").encode()


def build(work, image, *, generator=generate, traced=False):
    """Keep the driver's header search and assembler. Override only cc1plus."""
    raw = generator()
    (work/"delta.cc").write_bytes(raw)
    shutil.copyfile(r.HERE.parent/"functions/build", work/"build")
    plugin = work/"delta.so"
    proc = r.run(["bash", work/"build", r.TOOL, plugin], work)
    require(not proc.returncode and not proc.stderr and plugin.is_file(), "worker plugin")
    require(image.is_file() and os.access(image, os.X_OK), "missing cc1plus")
    engine = work/"engine"
    engine.mkdir(mode=0o700)
    (engine/"cc1plus").symlink_to(image.resolve(strict=True))
    driver = engine/"cxx"
    env = ""
    if traced:
        env = ("export IGCC_VARASM_LOG=" + shlex.quote(str(work/"witness.bin")) + "\n" +
               "export IGCC_VARASM_FIRST=" + shlex.quote(str(work/"events.first")) + "\n")
    driver.write_text('#!/bin/sh\n' + env + 'exec ' + shlex.quote(str(r.TOOL)) + ' -B' +
                      shlex.quote(str(engine)+'/') + ' "$@"\n')
    driver.chmod(0o700)
    identity = r.compiler(driver)
    require(identity["target"] == "x86_64-linux-gnu"
            and identity["cc1plus"] == r.sha_file(image), "wrong backend")
    return plugin, digest(raw), driver, identity


def read_report(root, pin):
    private(root)
    raw = read(root/"prepared.json", 1 << 20)
    require(sha(pin) and digest(raw) == pin, "unexpected report")
    doc = json.loads(raw)
    require(canonical(doc) == raw and doc["format"] == 1
            and sha(doc["image"]) and doc["source"] == digest(p.generate())
            and read(root/"baseline.json", 1 << 20) == canonical(doc["baseline"]),
            "unrecognized recording")
    result = {}
    for row in doc["rows"]:
        n = row["edits"]
        require(type(n) is int and n in (1, 2) and row["direct_ns"] > 0, "wrong edit")
        prior = result.setdefault(n, row)
        require(row["receipt"] == prior["receipt"], "conflicting controls")
    require(set(result) == {1, 2}, "missing control")
    return doc, result


def restore(root, job, meta, plugin, original, report, *, fast_scan=False):
    """Rebind the recording to the current fixture, keeping producer and consumer separate."""
    job.write(original)
    profile = r.profile(job, meta, plugin)
    inputs = r.headers(job)
    a = report["baseline"]
    producer = dict(profile, plugin=report["image"])
    context = digest(canonical(dict(profile=producer, headers=inputs[1], generated=report["source"],
                                    trace=a["traced"], witness=a["witness"], plan=a["plan"])))
    require(context == a["context"], "foreign fixture or compiler")
    anchor = load(root, "A", context, original, None)
    require(anchor.seal == a["seal"], "changed A")
    witness = read(root/"witness.bin", p.s.trace.LIMIT+1)
    first, keep, plan, info = p.derive((anchor.state, anchor.assembly, anchor.events), original, witness,
                                     fast_scan=fast_scan)
    require(all(a[k] == v for k, v in info.items()) and read(root/"selector.bin", p.PLAN_LIMIT) == plan,
            "selector reproduction")
    return p.Prepared(profile, inputs, context, anchor.seal, first, keep, plan), anchor.spans, len(anchor.index)


def options(job, plugin, root, through, *, state=None):
    state = root/"A/state.bin" if state is None else state
    return [f"-fplugin={plugin}", f"-fplugin-arg-delta-rollback={state}",
            f"-fplugin-arg-delta-events={job.out}/events", f"-fplugin-arg-delta-through={through}"]


def packet(source):
    name = source.name.encode("ascii")
    require(name == b"settings.cpp", "unsupported input")
    # lab6 accepts the same-file sibling protocol at the first include.
    return b"s" + bytes([len(name)]) + name + b"c"


def report_failure(code, diag):
    # Keep arbitrary diagnostic text private. Only report predefined categories.
    tag = "other"
    for needle, label in ((b"igcc-resume:", "parser"), (b"invalid worker", "streams"),
                          (b"function order", "order"), (b"initial UID", "uid"),
                          (b"initial label", "label"), (b"entry nothrow", "nothrow"),
                          (b"igcc experiment refused", "gate")):
        if needle in diag:
            tag = label
            break
    match = re.search(rb"igcc experiment refused at ([0-9]{1,8}):", diag)
    pos = int(match[1]) if match else 0
    print("worker", tag, "status", code, "frame", pos, "bytes", len(diag), file=sys.stderr, flush=True)


class Parser(Parent):
    """Own a stable .s file for the parser. The assembler sees only validated joined bytes."""
    def __init__(self, job, driver, plugin, root, through, *, state=None):
        self.trial = job
        self.state = root/"A/state.bin" if state is None else state
        self.pin = None
        args = options(job, plugin, root, through, state=self.state)
        self.expected = job.command(r.TOOL, assembly=True)
        self.expected[1:1] = args
        directory = job.out/"parser"
        directory.mkdir(mode=0o700)
        super().__init__(replace(job, out=directory, flags=[*args, *job.flags]), driver)

    def observe(self):
        require(not self.prefix_diagnostics and self.proc.stdin.write(b"w") == 1, "prefix")
        dirs, hits, misses, size = self.receive(b"inputs", 4)
        require(dirs > 0 and hits > 0 and misses >= 0 and size > 0
                and not self.diagnostics(), "missing include guard")
        return dict(dirs=dirs, hits=hits, misses=misses, path_bytes=size,
                    tokens=self.tokens, parent_kib=self.rss_kib, parse_ns=self.setup_ns)

    def worker(self, cmd, cwd):
        trial = self.trial
        require(cmd == self.expected and cwd == trial.cwd
                and not any(os.path.lexists(trial.out/name) for name in ("events", "events.positions"))
                and not trial.asm.exists() and not trial.dep.exists(), "unexpected request")
        self.job.reset()
        request = packet(trial.source)
        require(self.proc.stdin.write(request) == len(request), "short request")
        code, rss, faults, _, _ = self.receive(b"done", 5)
        diag = self.diagnostics()
        if code or diag:
            report_failure(code, diag)
            raise ValueError("worker refused")
        self.metrics = dict(worker_kib=rss, minor_faults=faults)
        info = diagnose.refusal(read(trial.out/"events", 1 << 24))
        if info is not None:
            print("continued", info, file=sys.stderr, flush=True)
            raise ValueError("GCC resumed full compilation")
        # Preserve the inode in the live compiler. anchored.replay consumes a copy.
        for src, dest in ((self.job.asm, trial.asm), (self.job.dep, trial.dep)):
            with dest.open("xb") as out:
                out.write(read(src))
        return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")


def validate(anchor, partial, marks, stats, active, mapped):
    require(len(stats["changes"]) == len(mapped) and all(c["index"] in possible
            for c, possible in zip(stats["changes"], mapped.values(), strict=True)), "changed frames")
    data, gaps, retained = probe.project(anchor, partial, marks, stats, active)
    stats["pool"] = retained
    stats["discarded"] = probe.anchored.tail(anchor, data, stats)
    intervals = probe.compare(anchor, data, gaps, stats)
    if not probe.accepted(stats, intervals):
        import refusal
        failure = ValueError("changed interval or retained function")
        refusal.annotate(failure, refusal.Stage.SUFFIX, refusal.suffix, retained, intervals)
        raise failure
    return dict(skipped=retained["skipped"], retained=retained["compiled"],
                gaps=sum(intervals["counts"].values()))


def match(control, assembly, candidate, joined, stats):
    try:
        return checked(control, assembly, candidate, joined)
    except Exception as exc:
        import refusal
        refusal.annotate(exc, refusal.Stage.CONTROL, refusal.compare, control, assembly, candidate, joined, stats)
        raise


def one(parser, root, meta, plugin, prep, original, edited, prior, verify, reverse, *,
        overlap=False, frozen=None, saved_plan=None):
    job = parser.trial
    job.write(edited)
    if verify and reverse:
        control, ordinary_s = r.ordinary(job)
    start = now()
    saved_plan = prep.plan if saved_plan is None else saved_plan
    require(r.profile(job, meta, plugin) == prep.profile and r.headers(job) == prep.inputs
            and read(job.source) == edited and read(root/"selector.bin", p.PLAN_LIMIT) == saved_plan,
            "changed inputs")
    anchor = (load(root, "A", prep.context, original, None) if frozen is None
              else frozen.check(root, prep, original))
    require(anchor.seal == prep.seal, "anchor changed")
    if parser.pin:
        require(digest(read(parser.state)) == parser.pin, "new state changed")
    limit, mapped = probe.predict(anchor.spans, original, edited)
    require(len(mapped) == prior["edits"], "edit count")
    through, active = warm.window(prep.first, prep.keep, limit, len(anchor.index))
    path = job.out/"events.plan"
    with path.open("xb") as out:
        out.write(prep.plan)
    require(read(path, p.PLAN_LIMIT) == prep.plan, "plan copy")
    ready = now()
    if overlap:
        import pipeline
        candidate, joined, stats = pipeline.replay(
            job, plugin, anchor, parser.state, through, parser, mapped)
    else:
        candidate, joined, stats = probe.anchored.replay(
            job, plugin, anchor, parser.state, through, compile_asm=parser.worker)
    assembled = now()
    counts = validate(anchor, read(job.out/"poisoned.bin"), read(job.out/"events.positions", 1 << 24),
                      stats, active, mapped)
    del anchor
    require(read(job.source) == edited and r.headers(job) == prep.inputs
            and r.include_paths(job, candidate.deps) == prep.inputs[0]
            and r.sha_file(plugin) == prep.profile["plugin"] and read(path, p.PLAN_LIMIT) == prep.plan
            and read(root/"selector.bin", p.PLAN_LIMIT) == saved_plan, "post-check")
    if frozen is None:
        require(load(root, "A", prep.context, original, None).seal == prep.seal, "changed A")
    else:
        frozen.check(root, prep, original)
    if parser.pin:
        require(digest(read(parser.state)) == parser.pin, "live state drift")
    for name in ("events", "events.plan", "events.positions", "poisoned.bin"):
        (job.out/name).unlink()
    end = now()
    receipt = dict(**candidate.signatures(), asm=digest(joined))
    receipt_ok(receipt, joined)
    if set(prior) == {"edits"}:
        require(verify, "missing independent controls")
    else:
        require(receipt == prior["receipt"] and all(prior[k] == v for k, v in counts.items())
                and through == prior["through"], "recorded control mismatch")
    row = dict(edits=len(mapped), through=through, **counts, **parser.metrics,
               prep_ns=ready-start, replay_ns=assembled-ready, check_ns=end-assembled,
               compile_ns=stats["compile_ns"], join_ns=stats["prepare_ns"],
               assemble_ns=stats["assemble_ns"], total_ns=end-start, receipt=receipt)
    if overlap:
        row.update({k: stats[k] for k in
                    ("checkpoint_ns", "launch_ns", "after_checkpoint_ns", "overlap_ns")})
    if verify:
        if not reverse:
            control, ordinary_s = r.ordinary(job)
        require(match(control, ordinary_s, candidate, joined, stats) == receipt, "new control mismatch")
        row.update(control_first=reverse, direct_ns=control.elapsed)
    return row


def run(archive, root, image, pin, rounds, verify, recapture=False, fast_scan=False):
    start = now()
    doc, controls = read_report(root, pin)
    work = root/"work"
    work.mkdir(mode=0o700)
    try:
        t0 = now()
        plugin, source, driver, engine = build(work, image)
        plugin_ns = now()-t0
        print("engine_and_plugin_ns", plugin_ns, flush=True)
        unpack = now()
        r.unpack(work, archive)
        jobs, meta = r.group(work, "lua")
        job, = (x for x in jobs if x.source == work/"ide"/r.INPUT)
        sources = r.versions(job.source.read_bytes())
        require(meta["options"] == p.s.settings.OPTIONS and "-O0" in job.flags
                and {k:digest(v) for k, v in sources.items()} == p.s.settings.SOURCES, "workload")
        fixture_ns = now()-unpack
        bound = now()
        prep, spans, size = restore(root, job, meta, plugin, sources["A"], doc, fast_scan=fast_scan)
        first_limit, _ = probe.predict(spans, sources["A"], sources["B"])
        through, _ = warm.window(prep.first, prep.keep, first_limit, size)
        print("restore_ns", now()-bound, "through", through, flush=True)
        rows = []
        session_root = root
        if recapture:
            session_root = work/"new"
            (session_root/"A").mkdir(mode=0o700, parents=True)
        with Parser(job, driver, plugin, session_root, through) as parser:
            detail = parser.observe()
            setup_ns = now()-start-fixture_ns
            p.report("parser", dict(**detail, setup_ns=setup_ns))
            if recapture:
                elapsed = now()
                detail["state_diff"] = diagnose.capture(parser, root, prep, sources["A"], doc["baseline"])
                detail["new_A_ns"] = now()-elapsed
                setup_ns = now()-start-fixture_ns
                print("new_A_ns", detail["new_A_ns"], "total_setup_ns", setup_ns, flush=True)
            for i in range(rounds):
                for j, slot in enumerate(("B", "C") if i % 2 == 0 else ("C", "B")):
                    row = one(parser, root, meta, plugin, prep, sources["A"], sources[slot],
                              controls[1 if slot == "B" else 2], verify, bool(j))
                    p.report(slot, row)
                    rows.append(row)
            require(not parser.diagnostics(), "late diagnostic")
        require(r.compiler(driver) == engine and r.sha_file(plugin) == prep.profile["plugin"]
                and read_report(root, pin)[0] == doc, "engines changed")
        return dict(format=1, verified_fresh=verify, source=source, image=prep.profile["plugin"], fast_scan=fast_scan,
                    engine=engine, recording=pin, engine_and_plugin_ns=plugin_ns,
                    fixture_ns=fixture_ns, setup_ns=setup_ns, parser=detail, rows=rows)
    finally:
        shutil.rmtree(work)


def main():
    cli = ArgumentParser(description=__doc__)
    for name in ("archive", "root", "cc1plus", "out"):
        cli.add_argument(name, type=Path)
    cli.add_argument("--report-sha256", required=True)
    cli.add_argument("--rounds", type=int, choices=range(1, 11), default=1)
    cli.add_argument("--verify", action="store_true", help="also run fresh -c and -S controls")
    cli.add_argument("--recapture", action="store_true", help="also record A under this parser")
    cli.add_argument("--fast-scan", action="store_true")
    a = cli.parse_args()
    os.umask(0o077)
    start = now()
    out = a.out.absolute()
    out.mkdir(mode=0o700)
    private(out)
    doc = run(a.archive.absolute(), a.root.absolute(), a.cc1plus.absolute(),
              a.report_sha256, a.rounds, a.verify, a.recapture, a.fast_scan)
    doc["wall_ns"] = now()-start
    p.persist(out/"live.json", canonical(doc))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        t, lines = exc.__traceback__, []
        while t:
            name = Path(t.tb_frame.f_code.co_filename).stem
            if name in ("live", "diagnose", "prepare", "warm", "selective", "snapshot", "run_cache", "driver",
                        "boundary", "probe", "anchored", "check", "run_settings"):
                lines.append(f"{name}:{t.tb_lineno}")
            t = t.tb_next
        print("declined", type(exc).__name__, lines, file=sys.stderr)
        sys.exit(2)
