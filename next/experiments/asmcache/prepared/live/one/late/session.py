# SPDX-License-Identifier: GPL-3.0-or-later
"""One compiler paused before expand. No edited output is accepted without a full independent GCC."""
from collections import Counter, defaultdict
from dataclasses import dataclass
import os
from pathlib import Path
import re
import shlex
import sys
from time import monotonic_ns as now
from types import SimpleNamespace

from late_source import HERE, SPLICE, generate, pinned

sys.path.insert(0, str(HERE.parent))
import combined as c
from combined import live, p, r, digest, require, read
import refusal
from refusal import Stage

for filename in ("semantic.py", "tokens.py"):
    pinned(filename)
sys.path.insert(0, str(SPLICE))
import semantic as sem
import tokens

require(Path(sem.__file__).resolve() == SPLICE/"semantic.py"
        and Path(tokens.__file__).resolve() == SPLICE/"tokens.py", "different probe")


def build(work, image, eh_counter, *, bool_calls=False):
    def source():
        raw = c.generate()
        if eh_counter:
            import counter
            raw = counter.generate(raw)
        raw = generate(raw)
        if bool_calls:
            import bool_source
            raw = bool_source.extend(raw)
        return c.pipeline.instrument(raw)
    plugin, pin, ordinary, engine = live.build(work, image, generator=source, traced=True)
    # The late checkpoint owns stdin/stdout. Do not also stop after the header.
    driver = work/"after-ipa"
    with driver.open("x") as out:
        out.write('#!/bin/sh\nunset IGCC_EXPERIMENT_CUT\nexec '+shlex.quote(str(ordinary))+' "$@"\n')
    driver.chmod(0o700)
    require(r.compiler(driver) == engine, "driver drift")
    return plugin, pin, driver, engine


def claims(raw):
    groups = defaultdict(list)
    rows = r.lines(raw)
    require(1 < len(rows) <= 4097 and rows[-1] == "E "+str(len(rows)-1), "claim count")
    rows.pop()
    for row in rows:
        require(re.fullmatch(r"[0-9]{1,10}( [0-9]{1,10}){3} [01] [01]", row), "claim format")
        a, b, d, emitted, foreign, derived = map(int, row.split())
        require(min(a, b, d) > 0, "claim location")
        groups[a, b, d].append((emitted, foreign, derived))
    return dict(groups)


def bind(facts, lowering, evidence, pos, index):
    locations = [item.key for values in facts.values() for item in values]
    require(Counter(locations) == Counter({k:len(v) for k, v in evidence.items()})
            and all(1 <= i <= len(index) and index[i-1] == at for i, at in pos.items()),
            "bad source map")
    accepted = {}
    for location, values in facts.items():
        if len(values) != 1:
            continue
        fact, = values
        if (evidence[fact.key] != [(1, 0, 0)] or len(lowering.get(fact.key, ())) != 1
                or fact.key[1:] != location):
            continue
        site, = lowering[fact.key]
        require(site[0] in pos and site[1] == fact.decl, "different declaration")
        accepted[location] = fact, site
    return accepted


@dataclass(frozen=True)
class Catalog:
    source: bytes
    allowed: dict
    codes: dict
    positions: dict
    frames: int
    total: int
    copied: int
    derived: int

    @classmethod
    def load(cls, work, source, index):
        paths = [work/n for n in ("facts", "offsets", "claims")]
        raw = [read(path, 1 << 22) for path in paths]
        facts = sem.facts(paths[0])
        codes, lowering, pos, count = sem.boundaries(paths[1])
        evidence = claims(raw[2])
        require(count == len(index) and raw == [read(path, 1 << 22) for path in paths],
                "source observations changed")
        accepted = bind(facts, lowering, evidence, pos, index)
        all_sites = [row for values in evidence.values() for row in values]
        return cls(source, accepted, codes, pos, count, len(all_sites),
                   sum(x[1] for x in all_sites), sum(x[2] for x in all_sites))

    def select(self, edited, through):
        chosen = []
        for edit in sem.edits(self.source, edited):
            key = edit.line, edit.column
            require(key in self.allowed, "no unique body")
            fact, site = self.allowed[key]
            require(site[0] <= through, "edit beyond checkpoint")
            chosen.append((edit, fact, site))
        require(len({site[0] for _, _, site in chosen}) == len(chosen), "two edits in one body")
        return chosen

    def prove(self, chosen, typed):
        require(len(typed) == len(chosen), "typed edit count")
        return [sem.patch(edit, fact, sem.single(typed[fact.key[1:]], "changed expression"), site,
                          self.codes) for edit, fact, site in chosen]

    def validate(self, requested, delta, backend):
        rows = r.lines(delta)
        require(rows.pop() == f"E {self.frames}", "unobserved tail")
        ids = sorted(request[3] for request in requested)
        changes = [line for line in r.lines(backend) if line and line[0].isdigit()]
        require(len(rows) == len(ids) == len(changes), "edited ranges")
        for line, mark, i in zip(rows, changes, ids, strict=True):
            require(re.fullmatch(r"[0-9]{1,12}( [0-9]{1,12}){4}", mark), "backend range")
            ordinal, left, right, start, end = map(int, mark.split())
            require(i == ordinal and self.positions[i] == (left, right)
                    and 0 <= start < end and line == f"F {i} {start} {end}", "wrong updated frame")


class Parser(c.Parser):
    def __init__(self, job, driver, plugin, root):
        super().__init__(job, driver, plugin, root, 0)
        self.plugin = plugin
        self.catalog = None
        self.inspect = sem.launch(job, plugin, job.out, "probe")
        self.inspect.asm = job.out/"inspect.s"
        self.inspect.dep = job.out/"inspect.d"

    def observe(self):
        require(not self.prefix_diagnostics and self.tokens == 1 and self.asm_offset >= 0
                and not self.job.dep.exists() and not self.diagnostics(), "late parent")
        return dict(parent_kib=self.rss_kib, to_first_expand_ns=self.setup_ns,
                    preamble_bytes=self.asm_offset)

    def probe(self):
        response = r.run(self.inspect.command(self.driver, assembly=True), self.trial.cwd)
        require(not response.returncode and not response.stdout and not response.stderr,
                "independent C++ probe refused")

    def prepare(self, through):
        work = self.trial.out
        self.decline_phase = Stage.MAP
        self.decline_info = dict(through=through)
        require(self.catalog is not None and not any(os.path.lexists(work/n)
                for n in ("result", "request", "delta", "inspect.s", "inspect.d")), "stale request")
        selected = self.catalog.select(read(self.trial.source), through)
        bodies = {site[0] for _, _, site in selected}
        self.decline_info.update(selected_sites=len(selected), selected_bodies=len(bodies),
                                 first_body=min(bodies), last_body=max(bodies))
        sem.write(work/"request", [item[1].key for item in selected])
        self.decline_phase = Stage.PROBE
        start = now()
        self.probe()
        elapsed = now()-start
        observed = read(work/"result", 1 << 18)
        typed = sem.facts(work/"result")
        self.decline_phase = Stage.PROOF
        self.decline_info["probe_sites"] = sum(map(len, typed.values()))
        require(observed == read(work/"result", 1 << 18), "changed observation")
        entries = self.catalog.prove(selected, typed)
        self.decline_info["verified_sites"] = len(entries)
        for path in (work/"request", work/"result", self.inspect.asm, self.inspect.dep):
            path.unlink(missing_ok=True)
        sem.write(work/"request", entries)
        return entries, elapsed

    def worker(self, cmd, cwd):
        job, work = self.trial, self.trial.out
        require(cwd == job.cwd and not job.dep.exists() and not job.asm.exists()
                and not any(os.path.lexists(work/n) for n in ("events", "events.positions", "events.through")),
                "prior worker output")
        self.job.reset()
        fresh = (work/"events.first").exists()
        start = now()
        if fresh:
            require(self.catalog is None and read(work/"events.first", 2) == b"A" and cmd == self.expected
                    and not self.state.exists() and not (work/"events.plan").exists()
                    and not (work/"witness.bin").exists(), "bad recording startup")
        else:
            prefix = "-fplugin-arg-delta-through="
            require(len(cmd) == len(self.expected) and cmd[:4] == self.expected[:4]
                    and self.expected[4] == prefix+"0" and cmd[5:] == self.expected[5:]
                    and re.fullmatch(prefix+r"[1-9][0-9]{0,5}", cmd[4]), "wrong command")
            through = int(cmd[4][len(prefix):])
            require(through < p.s.trace.CAP, "prefix out of range")
            records, probe_ns = self.prepare(through)
            request = read(work/"request", 1 << 14)
            encoded = c.WORD.pack(through)
            with (work/"events.through").open("xb") as out:
                out.write(encoded)
        send = now()
        if not fresh:
            self.decline_phase = Stage.NATIVE
        require(self.proc.stdin.write(b"b" if fresh else b"e") == 1, "late request")
        status, rss, faults = self.receive(b"done", 3)
        received = now()
        diag = self.diagnostics()
        if status or diag:
            live.report_failure(status, diag)
            exc = ValueError("worker failed")
            refusal.annotate(exc, Stage.NATIVE, refusal.worker, status, diag)
            raise exc
        require(rss > 0 and faults > 0, "invalid worker")
        log = read(work/"events", 1 << 24)
        declined = live.diagnose.refusal(log)
        if declined is not None:
            exc = ValueError("compiler resumed")
            refusal.annotate(exc, Stage.NATIVE, refusal.rollback, declined)
            raise exc
        self.metrics = dict(worker_kib=rss, minor_faults=faults, backend_ns=received-send)
        if not fresh:
            self.decline_phase = Stage.RANGES
            require(read(work/"events.through", 5) == encoded and read(work/"request", 1 << 14) == request,
                    "worker request changed")
            self.catalog.validate(records, read(work/"delta", 1 << 18), log)
            self.metrics.update(probe_ns=probe_ns, prepare_edits_ns=send-start-probe_ns, sites=len(records))
            for name in ("events.through", "request", "delta"):
                (work/name).unlink()
        for src, dst in ((self.job.asm, job.asm), (self.job.dep, job.dep)):
            with dst.open("xb") as out:
                out.write(read(src))
        if not fresh:
            self.decline_phase = Stage.JOIN
        return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")
