# SPDX-License-Identifier: GPL-3.0-or-later
"""A sealed, frozen-graph index which can drop one dependency group at a time."""
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent/k) for k in ("featureindex", "featureimpact/groups",
                                             "featureimpact/replay")]
import precompute as fast
from precompute import canonical, digest, h, j, need, read
import groups
import selective

KIND = "frozen-qt-selective-v1"
ERRORS = (*selective.INVALID, subprocess.SubprocessError)


def build(store, test, sources, generation, checker, *, frozen=False):
    """Freeze the command order, evidence, grouping and baseline before any edit."""
    state = store.load()
    entries = state["entries"]
    need(frozen is True and state["kind"] == h.KIND and digest(canonical(state)) == generation
         and 0 < len(sources) == len(entries) <= 256, "unsealed or incomplete graph")
    commands = [h.action(test, src) for src in sources]
    need(len(set(commands)) == len(commands) and set(entries) == set(commands),
         "ambiguous or unknown command")
    ordered = {key: entries[key] for key in commands}
    original = read(test.header)[0]
    index = selective.Index(store, test.header, ordered, frozen=True)
    need(index.old == original and list(index.payloads) == commands, "seed or slot drift")
    plan = groups.layout(test.header, index.owners, index.uses_mtime, len(commands))
    checker_id = digest(read(checker)[0])
    baseline = groups.run(checker, plan)
    need(digest(read(checker)[0]) == checker_id and read(test.header)[0] == original,
         "indexing drift")
    doc = dict(kind=KIND, generation=generation, checker=checker_id, commands=commands,
               selected=store.put(original), request=store.put(plan.request),
               roles=[[format(m, "x"), format(t, "x")] for m, t in plan.roles],
               features={k.decode("ascii"):format(v, "x") for k, v in index.features.items()},
               baseline=store.put(baseline))
    return store.put(canonical(doc)), len(index.owners), len(plan.roles)


def load_layout(request, roles, count):
    need(type(count) is int and 1 <= count <= 256 and type(roles) is list
         and 0 < len(roles) <= 32768, "invalid dimensions")
    all_slots = (1 << count) - 1
    masks = tuple((int(m, 16), int(t, 16)) for m, t in roles)
    need(masks == tuple(sorted(set(masks))) and
         all(0 < m <= all_slots and t >= 0 and not t & ~m for m, t in masks),
         "bad mask")
    binding = groups.sha(canonical([count, roles]))
    need(request.startswith(groups.MAGIC + binding + len(masks).to_bytes(4, "big"))
         and len(request) <= groups.MAXIMUM and groups.sha(request[:-32]) == request[-32:],
         "wrong request")
    return groups.Layout(request, masks, all_slots)


def choose(store, test, sources, generation, anchor, checker, *, frozen=False):
    """Require a trusted, content-pinned anchor and externally immutable inputs during lookup."""
    def decline(reason):
        return {src: (reason, None) for src in sources}, fast.Products()
    if frozen is not True or not sources:
        return decline("unfrozen")
    try:
        raw = store.get(anchor)
        doc = json.loads(raw)
        state = store.load()
        entries = state["entries"]
        need(digest(raw) == anchor and canonical(doc) == raw and doc["kind"] == KIND
             and doc["generation"] == generation and state["kind"] == h.KIND
             and digest(canonical(state)) == generation and digest(read(checker)[0]) == doc["checker"],
             "generation mismatch")
        current = read(test.header)[0]
        kind, key = h.classify(store.get(doc["selected"]), current)
        if kind == "unsupported-edit":
            return decline(kind)
        commands = [h.action(test, src) for src in sources]
        need(doc["commands"] == commands and len(commands) == len(entries)
             and set(entries) == set(commands), "different action set or order")
        plan = load_layout(store.get(doc["request"]), doc["roles"], len(commands))
        candidates = (plan.all_slots if kind == "unchanged" else
                      int(doc["features"].get(key.decode("ascii"), "0"), 16))
        if not candidates:
            return decline("recheck")
        allowed = plan.remaining(store.get(doc["baseline"]), groups.run(checker, plan),
                                 candidates, frozen=frozen)
        need(digest(read(checker)[0]) == doc["checker"] and read(test.header)[0] == current,
             "checker or input drift")
        live = fast.Products()
        decisions = {}
        for i, (src, action) in enumerate(zip(sources, commands, strict=True)):
            if not ((1 << i) & allowed):
                reason = "dependency" if (1 << i) & candidates else "recheck"
                decisions[src] = reason, None
                continue
            parts = entries[action]["parts"]
            dep = store.get(parts["dep"])
            test.target(src, dep, restore=True)
            live.preflight(store, parts["product"])
            decisions[src] = kind, (parts["product"], dep)
        return decisions, live
    except ERRORS:
        return decline("unavailable")
