# SPDX-License-Identifier: GPL-3.0-or-later
"""Bounded diagnostics for the frozen input. No paths, source fragments or stderr."""
import re

from boundary import FRAME, POISON
from prepare import digest, inspect, load, r, read, require


CAUSES = {
    b"initial label": "initial_label", b"initial UID": "initial_uid",
    b"entry nothrow": "entry_nothrow", b"fork unavailable": "fork_unavailable",
    b"rolled back": "rollback", b"more than one GIMPLE difference": "gimple",
    b"exit nothrow": "exit_nothrow", b"new decls": "next_uid",
    b"new labels": "next_label", b"stack alignment": "stack_alignment",
}


def refusal(data):
    parts = data.split(b"\n", 2)
    match = re.fullmatch(rb"continued ([0-9]{1,8}) (.{1,64})", parts[0])
    if not match:
        return None
    cause = CAUSES.get(match[2], "other")
    rollback = re.fullmatch(rb"rollback ([0-9]{1,8}) ([0-9]{1,8}) [0-9]{1,15}", parts[1]) \
        if len(parts) > 1 else None
    return dict(reason=cause, frame=int(match[1]), failed_at=int(rollback[2]) if rollback else 0)


def delta(before, after):
    if before == after:
        return -1
    return next((i for i, (x, y) in enumerate(zip(before, after)) if x != y),
                min(len(before), len(after)))


def frames(blob):
    cursor = 0
    while cursor < len(blob):
        data = FRAME.unpack_from(blob, cursor)
        cursor += FRAME.size
        yield data, blob[cursor:cursor+data[0]]
        cursor += data[0]


def compare(old, new):
    """Classify differences only. Never patch, normalize, or accept a differing state."""
    keys = ("length", "initial_label", "next_label", "ordinal", "start", "stop",
            "initial_uid", "next_uid", "entry_nothrow", "exit_nothrow", "align", "preferred")
    summary = {}
    for i, ((a, x), (b, y)) in enumerate(zip(frames(old), frames(new), strict=True), 1):
        for field, left, right in zip(keys, a, b, strict=True):
            if left != right:
                summary[field] = summary.get(field, 0)+1
                summary.setdefault("first_"+field, i)
                summary.setdefault("delta_"+field, right-left)
        if x != y:
            summary["gimple"] = summary.get("gimple", 0)+1
            if "first_gimple" not in summary:
                summary.update(first_gimple=i, gimple_offset=delta(x, y))
            if x.partition(b"\n\n")[2] != y.partition(b"\n\n")[2]:
                summary["body"] = summary.get("body", 0)+1
                summary.setdefault("first_body", i)
    return summary


def capture(parser, root, prep, original, baseline):
    """An independent, temporary A for this parser. The old snapshot is never replaced."""
    job = parser.trial
    anchor = load(root, "A", prep.context, original, None)
    require(anchor.seal == prep.seal and read(job.source) == original and r.headers(job) == prep.inputs,
            "changed source")
    r.reset(job)
    marker, plan = job.out/"events.first", job.out/"events.plan"
    with marker.open("xb") as fp:
        fp.write(b"A")
    with plan.open("xb") as fp:
        fp.write(prep.plan)
    require(read(plan) == prep.plan and not parser.state.exists(), "not fresh")
    parser.worker(parser.expected, job.cwd)
    marker.unlink()
    plan.unlink()
    state, assembly, events = read(parser.state), read(job.asm), read(job.out/"events", 1 << 24)
    require(POISON not in assembly and (job.out/"events.positions").stat().st_size == 0,
            "incomplete capture")
    index, spans = inspect((state, assembly, events), original)
    diff = compare(anchor.state, state)
    diff.update(frames=len(index), assembly_offset=delta(anchor.assembly, assembly),
                events_offset=delta(anchor.events, events), same_spans=spans == anchor.spans,
                same_index=index == anchor.index)
    print("A_fields", diff, flush=True)
    require(assembly == anchor.assembly and events == anchor.events
            and index == anchor.index and spans == anchor.spans, "parser changed A")
    proc = r.run([r.TOOL, "-c", job.asm, "-o", job.obj], job.cwd)
    require(not proc.returncode and not proc.stdout and not proc.stderr, "live A assembler")
    product = job.result(0, b"", 0).success()
    require(product.signatures() == baseline["receipt"] and r.headers(job) == prep.inputs
            and read(job.source) == original, "different A product")
    for name in ("events", "events.positions"):
        (job.out/name).unlink()
    parser.pin = digest(state)
    return diff
