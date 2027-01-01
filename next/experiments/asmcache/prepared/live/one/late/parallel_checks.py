# SPDX-License-Identifier: GPL-3.0-or-later
"""Overlap full state and header checks with the typed probe. Release no worker before the barrier."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from time import monotonic_ns as now

from session import c, digest, live, p, r, read, require


def interval(check):
    start = now()
    check()
    return start, now()


def shared(first, second, window):
    """Exact union of the two intersections. Never count a simultaneous interval twice."""
    a, b = first
    c0, d = second
    left, right = window
    require(a <= b and c0 <= d and left <= right, "inverted timing")
    def width(lo, hi):
        return max(0, min(hi, right)-max(lo, left))
    return width(a, b)+width(c0, d)-width(max(a, c0), min(b, d))


@dataclass(frozen=True)
class Barrier:
    headers: object
    snapshot: object
    source: bytes

    def finish(self, side, span):
        # The only successful path waits for both checks, even if the
        # semantic probe finished first. Exceptions invalidate this run.
        a, b = self.headers.result(), self.snapshot.result()
        return {side+"_headers_ns": a[1]-a[0], side+"_snapshot_ns": b[1]-b[0],
                side+"_shared_ns": shared(a, b, span)}


def checked_parser(parent):
    class Checked(parent):
        pending = None
        proof = None
        accepted = None

        def probe(self):
            start = now()
            super().probe()
            self.proof = start, now()

        def prepare(self, through):
            barrier = self.pending
            require(barrier is not None and self.accepted is None, "missing or used barrier")
            self.proof = None
            records, elapsed = super().prepare(through)
            require(self.proof and self.proof[1]-self.proof[0] <= elapsed, "missing typed probe")
            start = now()
            spans = barrier.finish("input", self.proof)
            spans["input_wait_ns"] = now()-start
            require(read(self.trial.source) == barrier.source, "source drift during proof")
            self.pending = None
            self.accepted = spans
            # The caller sends the worker request only after prepare returns.
            return records, elapsed
    return Checked


def submit(pool, parser, frozen, root, prep, original, edited):
    def headers():
        require(r.headers(parser.trial) == prep.inputs, "different dependencies")

    def snapshot():
        anchor = frozen.check(root, prep, original)
        require(anchor is frozen.anchor and anchor.seal == prep.seal
                and read(root/"selector.bin", p.PLAN_LIMIT) == prep.plan
                and parser.pin and digest(read(parser.state)) == parser.pin, "different state")

    return Barrier(pool.submit(interval, headers), pool.submit(interval, snapshot), edited)


def one(parser, root, meta, plugin, prep, original, edited, prior, verify, reverse, *,
        overlap, frozen, grouped=False):
    """Limited to late trials with independent controls and a fully checked resident A."""
    require(verify is True and overlap is True and frozen is not None and frozen.store is None
            and set(prior) == {"edits"} and parser.pending is None and parser.accepted is None,
            "requires a new verified trial")
    job = parser.trial
    job.write(edited)
    if reverse:
        control, ordinary_s = r.ordinary(job)
    start = now()
    require(r.profile(job, meta, plugin) == prep.profile and read(job.source) == edited,
            "changed driver, plugin or source")
    with ThreadPoolExecutor(max_workers=2) as pool:
        parser.pending = submit(pool, parser, frozen, root, prep, original, edited)
        # Use only the immutable, already verified in-memory copy for this
        # prediction. Neither the assembly nor a native reader can consume
        # the disk snapshot until prepare has passed both checks.
        anchor = frozen.anchor
        limit, mapped = p.probe.predict(anchor.spans, original, edited)
        require(len(mapped) == prior["edits"], "edit count")
        through, active = p.warm.window(prep.first, prep.keep, limit, len(anchor.index))
        if grouped:
            mapped, frames = parser.catalog.group(edited, through, mapped)
        path = job.out/"events.plan"
        with path.open("xb") as stream:
            stream.write(prep.plan)
        require(read(path, p.PLAN_LIMIT) == prep.plan, "plan copy")
        ready = now()
        candidate, joined, stats = c.pipeline.replay(job, plugin, anchor, parser.state, through, parser, mapped)
        assembled = now()
        require(parser.pending is None and parser.accepted is not None, "unchecked native replay")
        timings, parser.accepted = parser.accepted, None
        after = submit(pool, parser, frozen, root, prep, original, edited)
        left = now()
        counts = live.validate(anchor, read(job.out/"poisoned.bin"), read(job.out/"events.positions", 1 << 24),
                               stats, active, mapped)
        require(r.include_paths(job, candidate.deps) == prep.inputs[0]
                and r.sha_file(plugin) == prep.profile["plugin"] and read(path, p.PLAN_LIMIT) == prep.plan,
                "output validation")
        timings.update(after.finish("output", (left, now())))
        require(read(job.source) == edited, "changed source after replay")
    for name in ("events", "events.plan", "events.positions", "poisoned.bin"):
        (job.out/name).unlink()
    end = now()
    receipt = dict(**candidate.signatures(), asm=digest(joined))
    live.receipt_ok(receipt, joined)
    row = dict(edits=prior["edits"], through=through, **counts, **parser.metrics, **timings,
               prep_ns=ready-start, replay_ns=assembled-ready, check_ns=end-assembled,
               compile_ns=stats["compile_ns"], join_ns=stats["prepare_ns"],
               assemble_ns=stats["assemble_ns"], total_ns=end-start, receipt=receipt)
    row.update({key: stats[key] for key in
                ("checkpoint_ns", "launch_ns", "after_checkpoint_ns", "overlap_ns")})
    if grouped:
        require(row["sites"] == row["edits"] and len(frames) == len(mapped), "batch count")
        row["batch_frames"] = frames
    if not reverse:
        control, ordinary_s = r.ordinary(job)
    require(live.match(control, ordinary_s, candidate, joined, stats) == receipt, "fresh control mismatch")
    row.update(control_first=reverse, direct_ns=control.elapsed)
    return row
