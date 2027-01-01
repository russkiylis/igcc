# SPDX-License-Identifier: GPL-3.0-or-later
from copy import deepcopy
import json
import unittest

from repeated import POLICY, canonical, digest, expand, h, mix, independent, same_header
import verify_visits as verify


ORIGIN = (42, 81)
Q = b"QT_FEATURE_x"
R = b"QT_FEATURE_y"
HEADER = b"#define QT_FEATURE_x 1\n#define QT_FEATURE_y -1\n"
NAMES = h.definitions(HEADER)
ROWS = [b"d 42 81 "+k for k in (Q, R)]*2


def logs(rows, sizes=None):
    sizes = sizes or [len(HEADER)]*2
    events = b"regions 1\n" + b"".join(b"f 42 81 %d\n"%n for n in sizes)
    return {"events":events+b"end %d 0\n"%len(sizes),
            "features.log":b"features 1\n"+b"\n".join(rows)+b"\nend %d\n"%len(rows)}


class Archive:
    def __init__(self, records):
        self.blobs = {}
        header = self.put(HEADER)
        entries = {}
        for i, log in enumerate(records):
            parts = dict(selected=header, **{k:self.put(v) for k, v in log.items()})
            entries[str(i)] = dict(parts=parts, origin=list(ORIGIN))
        self.state = dict(kind=h.KIND, entries=entries)
        self.seal = digest(canonical(self.state))
        doc = dict(kind=mix.KIND, commands=list(entries),
                   selected=header, generation=self.seal, features={})
        self.id = self.put(canonical(doc))

    def put(self, raw):
        self.blobs[digest(raw)] = raw
        return digest(raw)

    def get(self, pin):
        raw = self.blobs[pin]
        h.need(pin == digest(raw), "wrong blob")
        return raw

    def load(self):
        return deepcopy(self.state)


class Gates(unittest.TestCase):
    def compare(self, data, expected):
        store = Archive([data])
        self.assertEqual(same_header(data, ORIGIN, HEADER, NAMES), expected)
        row = store.load()["entries"]["0"]
        self.assertEqual({key for key in NAMES if independent(store, row, key)}, expected)

    def test_repeated(self):
        self.compare(logs(ROWS), {Q, R})
        for sizes in ([len(HEADER)], [len(HEADER)]*3, [len(HEADER), 1]):
            self.compare(logs(ROWS, sizes), set())
        for bad in (ROWS[:-1], ROWS[::-1], ROWS+[ROWS[1]], [b"d 23 19 "+Q, *ROWS[1:]]):
            self.compare(logs(bad), set())
        for state in (b"d 9 3 ", b"n 0 0 ", b"u 42 81 ", b"u 27 52 ", b"x 0 0 "):
            for i in range(len(ROWS)+1):
                self.compare(logs(ROWS[:i]+[state+Q]+ROWS[i:]), {R})

    def test_bad_traces(self):
        for field in ("events", "features.log"):
            for extra in (b"", b"trailing", b"end 0\n"):
                sample = logs(ROWS)
                sample[field] = sample[field][:-1]+extra
                with self.assertRaises(ValueError):
                    same_header(sample, ORIGIN, HEADER, NAMES)
        with self.assertRaises(ValueError):
            same_header(logs(ROWS), (42, 0), HEADER, NAMES)

    def test_pins(self):
        store = Archive([logs(ROWS), logs(ROWS+[b"n 0 0 "+R]), logs(ROWS[:-1])])
        pin, extra = expand(store, store.id, store.seal, frozen=True)
        self.assertEqual(extra, {Q.decode():2, R.decode():1})
        doc = json.loads(store.get(pin))
        self.assertEqual(doc["features"], {Q.decode():"3", R.decode():"1"})
        self.assertEqual(doc["extension"], dict(policy=POLICY, parent=store.id))
        self.assertEqual(json.loads(store.get(store.id))["features"], {})
        for anchor, seal, frozen in ((pin, store.seal, True), (store.id, pin, True),
                                    (store.id, store.seal, False), (store.id, store.seal, 1)):
            with self.assertRaises(ValueError):
                expand(store, anchor, seal, frozen=frozen)

    def test_reports(self):
        case = dict(name="datestring-token", identity=digest(b"after"), refs={
            "one":dict(hits=40, receipt=digest(b"a")), "two":dict(hits=42, receipt=digest(b"b"))},
            consumer=verify.consumer("datestring-token"), changed=3, orders=[verify.order(0)])
        seed = dict(identity=digest(b"before"), control=dict(outputs=digest(b"old"), link_deps=1))
        gcc = dict(stage="gcc", total_ns=94, setup_ns=2, ninja_ns=92, edges=47, hits=0,
                   compiled=47, rules={}, noop=True, lookup_ns=0, link_deps=1, outputs=digest(b"new"))
        rows = dict(gcc=gcc)
        for s in ("one", "two"):
            ref = case["refs"][s]
            rows[s] = dict(gcc, stage=s, attempted=True, lookup_ns=1, memory_bytes=8,
                           **ref, compiled=47-ref["hits"])
            del rows[s]["rules"]
        case["rows"] = [rows]
        verify.case(case, 1, seed)
        for key, v in (("identity", seed["identity"]), ("orders", [verify.order(1)]),
                       ("changed", 6), ("changed", 0), ("consumer", verify.consumer("datestring"))):
            with self.assertRaises(ValueError, msg=key):
                verify.case(dict(case, **{key:v}), 1, seed)
        for key, v in (("hits", 45), ("receipt", digest(b"a")), ("stage", "one"),
                       ("outputs", seed["control"]["outputs"]), ("noop", False), ("lookup_ns", -1)):
            altered = deepcopy(case)
            altered["rows"][0]["two"][key] = v
            with self.assertRaises(ValueError, msg=key):
                verify.case(altered, 1, seed)
