# SPDX-License-Identifier: GPL-3.0-or-later
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import verify_index as v


def fixture():
    pin = lambda blob: v.old.digest(blob.encode())
    def step(side, changed=False, hits=0):
        row = dict(stage=side, edges=7, hits=hits, compiled=7-hits, link_deps=1, setup_ns=5,
                   total_ns=13, ninja_ns=8, lookup_ns=4 if side in ("index","batch") else 0,
                   noop=True, outputs=pin("changed" if changed else "original"))
        if side == "index":
            row.update(memory_bytes=hits*31, attempted=bool(hits))
        else:
            row.update(rules={})
            if side == "batch":
                row["rules"]["observed"] = 7-hits
                if hits:
                    row["rules"]["feature"] = hits
        return row
    pair = {s:step(s, True, 3 if s != "gcc" else 0) for s in v.SIDES}
    miss = {s:step(s, True, 0) for s in v.SIDES}
    return dict(format=2, reference=v.old.measurement(), identity=pin("ctx"), generation=pin("gen"),
                anchor=pin("anchor"), paths=81, jobs=4, seed=step("seed"), control=step("control"),
                seal_ns=2, index_ns=4, edits=[
                    dict(edit="QT_FEATURE_A", changed=True, checked=3, pairs=[pair,deepcopy(pair)]),
                    dict(edit="QT_FEATURE_B", changed=True, checked=0, pairs=[miss,deepcopy(miss)])])


class Receipts(unittest.TestCase):
    def setUp(self):
        self.raw = fixture()

    def check(self, raw):
        return v.check(raw, ["QT_FEATURE_A","QT_FEATURE_B"], 2, 4)

    def test_full_and_partial(self):
        result = self.check(self.raw)
        self.assertEqual(result["total"], [52]*3)
        self.assertEqual(result["cases"][0], [3,1,13,13,13,4,4,93,2,0])
        self.assertEqual(result["cases"][1][-3:], [0,0,0])

    def test_tamper(self):
        for field, val in [("total_ns", 20), ("compiled", 3), ("memory_bytes", 0),
                           ("hits", 3.0), ("attempted", False), ("lookup_ns", 7),
                           ("outputs", v.old.digest(b"other")), ("noop", 1), ("stage", "batch"),
                           ("link_deps", 0), ("ninja_ns", False), ("unexpected", True)]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                data = deepcopy(self.raw)
                data["edits"][0]["pairs"][1]["index"][field] = val
                self.check(data)

    def test_counters_and_order(self):
        for fn in [lambda x: x["edits"].reverse(),
                   lambda x: x["edits"][1]["pairs"].pop(),
                   lambda x: x["edits"][0].update(changed=False),
                   lambda x: x["edits"][0].update(checked=4),
                   lambda x: x["seed"].update(outputs=v.old.digest(b"other")),
                   lambda x: x.update(format=1), lambda x: x.update(jobs=0),
                   lambda x: x.update(reference="bad"), lambda x: x.update(seal_ns=0),
                   lambda x: x["edits"][1]["pairs"][1].pop("batch")]:
            with self.subTest(fn=fn), self.assertRaises(ValueError):
                data = deepcopy(self.raw)
                fn(data)
                self.check(data)

    def test_pinned_format(self):
        receipt = v.receipt
        with TemporaryDirectory() as tmp:
            checker = Path(tmp)/"inputs"
            checker.write_bytes(b"native-1")
            r = self.raw
            with self.assertRaises(ValueError):
                v.check(r, ["QT_FEATURE_A","QT_FEATURE_B"], 2, 4, checker)
            r.update(format=3, source=v.source(checker))
            for case in r["edits"]:
                pin = receipt({str(i): (v.digest(str(i).encode()), b"dep")
                               for i in range(case["checked"])})
                case.update(orders=[["gcc","batch","index"], ["index","batch","gcc"]],
                            restored=[pin, pin], expected=pin)
            check = lambda: v.check(r, ["QT_FEATURE_A","QT_FEATURE_B"], 2, 4, checker)
            self.assertEqual(check()["total"], [52]*3)
            with self.assertRaises(ValueError):
                self.check(r)
            edits = r["edits"][0]
            edits["orders"][0].reverse()
            with self.assertRaises(ValueError):
                check()
            edits["orders"][0].reverse()
            edits["restored"][1] = receipt({})
            with self.assertRaises(ValueError):
                check()
            edits["restored"][1] = edits["expected"]
            self.assertEqual(check()["total"], [52]*3)
            checker.write_bytes(b"native-2")
            with self.assertRaises(ValueError):
                check()

    def test_published_aggregates(self):
        sample = json.loads(Path(__file__).with_name("results.json").read_bytes())
        controls, cases, two = sample
        known = json.loads((Path(__file__).resolve().parents[1]/"featureholdout"/"sample.json").read_bytes())
        self.assertEqual(cases["edits"], [row["edit"] for row in known[3:]])
        for run in sample:
            self.assertEqual([run[k] for k in ("edges","paths","jobs","pairs")],
                             [47,7533,2 if run is two else 12,2])
            self.assertEqual(len(run["cases"]), len(run["edits"]))
            self.assertEqual(run["total"], [sum(2*row[i] for row in run["cases"]) for i in (2,3,4)])
            self.assertGreater(sum(run["initial"][1:]), run["initial"][0])
            for h, changed, gcc, old, new, before, after, memory, attempts, wins in run["cases"]:
                self.assertTrue(0 <= h <= 47 and changed in (0,1) and 0 <= wins <= 2)
                self.assertTrue(0 < after < before < old and 0 < after < new and gcc > 0)
                self.assertEqual(bool(h), bool(memory))
                self.assertEqual(attempts, 2 if h else 0)
        self.assertEqual([row[0] for row in cases["cases"]], [44,44,44,0,44])
        self.assertEqual([row[1] for row in cases["cases"]], [0,0,0,1,0])
        self.assertEqual(round(cases["total"][0]/cases["total"][2], 2), 2.60)
        self.assertEqual(controls["cases"][1][:2], [41,1])
        self.assertEqual(two["edits"], ["QT_FEATURE_datestring"])
        self.assertEqual(two["cases"][0][:2], [41,1])
        self.assertEqual(round(two["total"][0]/two["total"][2], 2), 4.87)

    def test_storage(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"group.json"
            blob = v.canonical(self.raw)+b"\n"
            path.write_bytes(blob)
            self.assertEqual(v.load(path), self.raw)
            path.write_bytes(blob+b"\n")
            with self.assertRaises(ValueError):
                v.load(path)


if __name__=="__main__":
    unittest.main()
