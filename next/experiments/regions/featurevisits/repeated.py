# SPDX-License-Identifier: GPL-3.0-or-later
"""Opt-in, two-visit experiment on a sealed, independently verified Qt graph."""
from collections import Counter
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"featuremix"))
import mixindex as mix
from mixindex import canonical, digest, h, j, need, read
from holdout import m
import run_mix as narrow

POLICY = "qt-frozen-complete-pair-v1"


def same_header(raw, origin, selected, definitions):
    """Two complete passes in definition order, with no read of a reusable feature."""
    need(origin[1] != 0, "missing file identity")
    m.slots.regions(raw["events"])
    prefix = b"f %d %d " % origin
    visits = [s for s in raw["events"].splitlines() if s.startswith(prefix)]
    if visits != [prefix + str(len(selected)).encode()]*2:
        return set()
    trace = raw["features.log"]
    history = m.slots.parse(trace)
    ordered = [k for k in definitions if h.NAME.fullmatch(k)]
    label = b"d %d %d " % origin
    observed = [s[len(label):] for s in trace.splitlines() if s.startswith(label)]
    if observed != ordered*2:
        return set()
    # Any use, negative test, undefinition, third definition or definition in
    # another file prohibits reuse, even if both replacements look the same.
    return {k for k in ordered if history.get(k) == [("d", origin)]*2}


def expand(store, anchor, generation, *, frozen=False):
    """Derive a different content pin. Do not replace the original manifest or plan."""
    raw = store.get(anchor)
    doc = json.loads(raw)
    state = store.load()
    need(frozen is True and digest(raw) == anchor and canonical(doc) == raw
         and doc["kind"] == mix.KIND and "extension" not in doc
         and state["kind"] == h.KIND and generation == doc["generation"]
         and digest(canonical(state)) == generation, "different generation")
    selected = store.get(doc["selected"])
    definitions = h.definitions(selected)
    commands = doc["commands"]
    need(len(commands) == len(state["entries"]) <= 256 and set(commands) == set(state["entries"]),
         "incomplete graph")
    grants = {}
    for i, command in enumerate(commands):
        row = state["entries"][command]
        parts = row["parts"]
        need(parts["selected"] == doc["selected"], "different header")
        logs = {k:store.get(parts[k]) for k in ("events", "features.log")}
        permitted = same_header(logs, tuple(row["origin"]), selected, definitions)
        for key in permitted:
            key = key.decode("ascii")
            grants[key] = grants.get(key, 0) | (1 << i)
    for key, extra in grants.items():
        old = int(doc["features"].get(key, "0"), 16)
        need(not old & extra, "overlapping proofs")
        doc["features"][key] = format(old | extra, "x")
    doc["extension"] = dict(policy=POLICY, parent=anchor)
    return store.put(canonical(doc)), {k:v.bit_count() for k, v in grants.items()}


def independent(store, row, key):
    """Independent reference for the extra evidence on a single command and key."""
    parts = row["parts"]
    origin = tuple(row["origin"])
    header = store.get(parts["selected"])
    lines = store.get(parts["events"]).splitlines()
    m.slots.regions(store.get(parts["events"]))
    visits = [int(cols[3]) for cols in (s.split() for s in lines[1:-1])
              if cols[0] == b"f" and tuple(map(int, cols[1:3])) == origin]
    if len(visits) != 2 or set(visits) != {len(header)} or not origin[1]:
        return False
    data = store.get(parts["features.log"])
    m.slots.parse(data)
    wanted = [k for k in h.definitions(header) if h.NAME.fullmatch(k)]
    stream = []
    for line in data.splitlines()[1:-1]:
        kind, dev, ino, symbol = line.split()
        defined_here = kind == b"d" and (int(dev), int(ino)) == origin
        if symbol == key and not defined_here:
            return False
        if defined_here:
            stream.append(symbol)
    n = len(wanted)
    return key in wanted and stream[:n] == wanted and stream[n:] == wanted


def expected(store, test, sources, generation, key, original, changed):
    """The slow oracle checks each non-selected input with the edited .cpp still present."""
    need(h.classify(original, changed) == ("feature", key)
         and read(test.header)[0] == changed, "not a supported edit")
    narrow_hits = narrow.selected(h.lookup(store, test, sources, generation, frozen=True))
    # Holdout on the unchanged header is an upper bound. It cannot by itself
    # authorize any additional hits in the actual mixed edit.
    with narrow.p.replaced(test.header, changed, original):
        unchanged = narrow.selected(h.lookup(store, test, sources, generation, frozen=True))
    entries = store.load()["entries"]
    need(all(unchanged.get(k) == v for k, v in narrow_hits.items()), "inconsistent control")
    extras = {s:payload for s, payload in unchanged.items() if s not in narrow_hits
              and independent(store, entries[h.action(test, s)], key)}
    return narrow_hits, narrow_hits | extras
