# SPDX-License-Identifier: GPL-3.0-or-later
"""A single, conservative proof for one externally frozen Qt build graph."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"featureholdout"))
import holdout as h
from holdout import canonical, digest, j, m, need, read

MAGIC = b"igcc-inputs-1\0"
KIND = "frozen-qt-group-v1"
MAX_LIVE = 128 << 20


def packed(header, paths):
    chosen = os.fsencode(header)
    need(chosen in paths and all(p.startswith(b"/") and b"\x00" not in p and
         1 < len(p) <= 4096 for p in paths), "expected absolute observed paths")
    return MAGIC + chosen + b"\0" + b"".join(p+b"\0" for p in sorted(paths))


def signature(binary, request):
    need(binary.is_absolute() and request.startswith(MAGIC), "missing checker")
    proc = subprocess.run([binary], input=request, capture_output=True,
                          env={"LC_ALL":"C", "PATH":"/usr/bin:/bin"}, timeout=30)
    need(not proc.returncode and not proc.stderr and re.fullmatch(b"[a-f0-9]{64}\n", proc.stdout),
         "input checker refused")
    return proc.stdout[:-1].decode("ascii")


def permitted(keys, origin, length, logs):
    """Evaluate all switches once, using the same proof as holdout.evidence."""
    m.slots.regions(logs["events"])
    prefix = b"f %d %d " % origin
    visits = [s for s in logs["events"].splitlines() if s.startswith(prefix)]
    if visits != [prefix + str(length).encode()]:
        return []
    history = m.slots.parse(logs["features.log"])
    return sorted(k.decode("ascii") for k in keys if m.slots.history(history, k, origin) is None)


def build(store, test, sources, generation, checker, *, frozen=False):
    """Run only after a successful independent check of all seed products."""
    need(frozen is True and sources, "frozen graph required")
    state = store.load()
    need(state["kind"] == h.KIND and digest(canonical(state)) == generation, "stale generation")
    original = read(test.header)[0]
    keys = h.definitions(original)
    entries, paths = {}, set()
    inspector = m.shared._Batch(test.header, None)
    for src in sources:
        command = h.action(test, src)
        item = state["entries"].get(command)
        if item is None:
            continue
        parts = item["parts"]
        dep = store.get(parts["dep"])
        need(store.get(parts["selected"]) == original and
             m.dependencies(dep)[0].resolve() == src, "wrong input")
        names = tuple(m.direct.queries(store.get(parts["search"])))
        selected, stamp, origin = inspector.inspect(m.shared.Request(names, dep))
        need((selected, stamp, list(origin)) == (original, item["stamp"], item["origin"]),
             "seed changed before indexing")
        # Keep raw spellings, including ./ and .. . Path normalisation can
        # change the result in directories containing symbolic links.
        paths.update(n[1:] for n in names)
        paths.update(dep[8:-1].replace(b"\\\n", b" ").split())
        logs = {k:store.get(parts[k]) for k in ("events", "features.log")}
        allow = permitted(keys, origin, len(original), logs)
        need(command not in entries, "ambiguous command")
        entries[command] = [parts["product"], parts["dep"], allow]
    need(entries and set(entries) == set(state["entries"]), "incomplete fixture")
    request = packed(test.header, paths)
    before = digest(read(checker)[0])
    stamp = signature(checker, request)
    need(digest(read(checker)[0]) == before and read(test.header)[0] == original, "indexing drift")
    bundle = dict(kind=KIND, generation=generation, checker=before, selected=store.put(original),
                  request=store.put(request), stamp=stamp, entries=entries)
    return store.put(canonical(bundle)), len(paths)


class Products:
    """Use the bytes verified at lookup for exactly one graph request per source."""
    def __init__(self):
        self.data = {}
        self.size = 0

    def preflight(self, store, pin):
        if pin in self.data:
            return
        raw = store.get(pin)
        need(raw.startswith(b"\x7fELF") and len(raw)+self.size <= MAX_LIVE,
             "invalid or oversized restore")
        self.data[pin] = raw
        self.size += len(raw)

    def get(self, pin):
        return self.data[pin]


def possible(store, header, anchor):
    """A negative answer is only a decision to run ordinary GCC on every edge."""
    try:
        raw = store.get(anchor)
        doc = json.loads(raw)
        need(doc["kind"] == KIND and digest(raw) == anchor, "unrecognized shortcut index")
        kind, key = h.classify(store.get(doc["selected"]), read(header)[0])
        if kind == "unchanged":
            return True
        return kind == "feature" and any(key.decode("ascii") in row[2]
                                         for row in doc["entries"].values())
    except h.INVALID:
        return False


def choose(store, test, sources, generation, anchor, checker, *, frozen=False):
    """Missing, unsupported or invalid state means every edge goes through GCC."""
    def decline(reason):
        return {src:(reason, None) for src in sources}, Products()
    if frozen is not True:
        return decline("unfrozen")
    try:
        raw = store.get(anchor)
        doc = json.loads(raw)
        need(digest(raw) == anchor and canonical(doc) == raw and doc["kind"] == KIND and
             doc["generation"] == generation and digest(canonical(store.load())) == generation
             and digest(read(checker)[0]) == doc["checker"], "generation mismatch")
        current = read(test.header)[0]
        kind, key = h.classify(store.get(doc["selected"]), current)
        if kind == "unsupported-edit":
            return decline(kind)
        request = store.get(doc["request"])
        need(request.startswith(MAGIC + os.fsencode(test.header) + b"\0")
             and signature(checker, request) == doc["stamp"] and read(test.header)[0] == current,
             "uncertain group inputs")
        choices = {}
        live = Products()
        for src in sources:
            entry = doc["entries"].get(h.action(test, src))
            if entry is None:
                choices[src] = "unrecorded", None
            elif kind == "feature" and key.decode("ascii") not in entry[2]:
                choices[src] = "recheck", None
            else:
                product, dep, _ = entry
                dep = store.get(dep)
                test.target(src, dep, restore=True)
                live.preflight(store, product)
                choices[src] = kind, (product, dep)
        return choices, live
    except (*h.INVALID, subprocess.SubprocessError):
        return decline("unavailable")
