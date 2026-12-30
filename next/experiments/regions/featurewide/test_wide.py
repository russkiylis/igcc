#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline checks of the actual cross report and refusal cases."""
import gzip
import json
from pathlib import Path
import unittest

import labels
import verify
import wide

HERE = Path(__file__).resolve().parent
RAW = (HERE/"mac.json.gz").read_bytes()


def load():
    return json.loads(gzip.decompress(RAW))


class Reports(unittest.TestCase):
    def test_observations(self):
        data = load()
        verify.validate(data)
        s = data["summary"]
        self.assertEqual(s["baseline"], {"clean":45,"missing-linux-mkspec":1})
        self.assertEqual((s["attempted"], s["clean"], s["changed"], s["deps_changed"]), (46,45,5,0))
        self.assertEqual(s["rules"], {"candidate":40,"observed":3,"visit-count":2})
        self.assertEqual(data["skipped"], {"mocs_compilation.cpp":"no-compatible-autogen"})
        self.assertEqual(set(data["features"]),set(data["inventory"]))
        for key,count in (("visible",3497),("read",401),("repeated",84),
                          ("read_and_repeated",18),("single_unused",3030)):
            self.assertEqual(sum(row[key] for row in data["features"].values()),count)
        self.assertEqual(data["features"]["permissions"],dict(
            visible=45,read=5,repeated=2,read_and_repeated=2,single_unused=40,mutation=0,absent_query=0))

    def test_false_approval(self):
        data = load()
        data["rows"]["imagecontainer.cpp"]["decision"] = "candidate"
        with self.assertRaises(ValueError):
            verify.validate(data)
        data = load()
        data["rows"]["changestatecommand.cpp"]["reference"]["status"] = 1
        with self.assertRaises(ValueError):
            verify.validate(data)

    def test_distinct_readers(self):
        data = load()
        rows = {name:r for name,r in data["rows"].items() if r["baseline"]=="clean"}
        readers = {}
        for key in data["inventory"]:
            group = frozenset(name for name,r in rows.items() if "u" in r["features"].get(key,""))
            readers.setdefault(group,set()).add(key)
        trio = frozenset(("inputeventcommand.cpp","nodeinstanceserverinterface.cpp",
                          "requestmodelnodepreviewimagecommand.cpp"))
        pair = frozenset(("imagecontainer.cpp","valueschangedcommand.cpp"))
        self.assertEqual(len(readers),5)
        self.assertEqual(len(readers[frozenset()]),108)
        self.assertEqual(len(readers[frozenset(rows)]),8)
        self.assertEqual(len(readers[trio]),9)
        self.assertIn("datestring",readers[trio])
        self.assertEqual(readers[pair],{"sharedmemory","systemsemaphore"})
        self.assertEqual(readers[trio|pair],{"permissions","library"})
        self.assertEqual(sum(not v["visible"] for v in data["features"].values()),4)

    def test_consistent_renumbering(self):
        a = b".LFB12:\n.LFE12:\n.long .LLSDA12-.\n"
        b = a.replace(b"12",b"10")
        self.assertTrue(labels.compare(a,b)["labels_only"])
        self.assertFalse(labels.compare(a,b.replace(b"LSDA10",b"LSDA11"))["labels_only"])
        self.assertFalse(labels.compare(a,b+b"nop\n")["labels_only"])
        self.assertFalse(labels.compare(a+b".LFB13:\n",b+b".LFB10:\n")["labels_only"])

    def test_explanation(self):
        records = load()["rows"]
        data = json.loads((HERE/"mac-labels.json").read_bytes())
        self.assertEqual(data["report"],labels.fingerprint(RAW))
        self.assertEqual(data["script"],labels.fingerprint((HERE/"labels.py").read_bytes()))
        actual = {n for n,r in records.items() if r["initial"]["output"]!=r["final"]["output"]}
        self.assertEqual(set(data["rows"]),actual)
        for row in data["rows"].values():
            self.assertTrue(row["labels_only"] and row["different_lines"]>0)
            self.assertEqual(set(row["shifts"]),{"-2"})
            self.assertTrue(0 < row["shifts"]["-2"] <= row["groups"])

    def test_controls(self):
        data = json.loads((HERE/"mac-controls.json").read_bytes())
        self.assertEqual(data["script"],labels.fingerprint((HERE/"controls.py").read_bytes()))
        self.assertEqual(data["images"],load()["images"])
        commands = data["edits"]
        change = commands["changestatecommand.cpp"]
        inp = commands["inputeventcommand.cpp"]
        self.assertEqual(sum(map(len,commands.values())),7)
        self.assertTrue(change["datestring"]["equal_product"])
        self.assertEqual(change["datestring"]["events"],"d")
        self.assertEqual(inp["datestring"]["events"],"du")
        self.assertFalse(inp["datestring"]["equal_product"] or inp["datestring"]["labels_only"])
        self.assertTrue(inp["datestring"]["equal_deps"])
        self.assertEqual(inp["wheelevent"]["status"],1)
        for cmd in commands.values():
            self.assertFalse(cmd["version_tagging"]["equal_product"] or cmd["version_tagging"]["equal_deps"])

    def test_side_outputs_excluded(self):
        flags = [*wide.native.gate.BASIC, "-g", "-frandom-seed=features"]
        self.assertTrue(wide.native.gate.options(flags))
        for extra in (["-fdump-go-spec=exports.go"], ["-E", "-dM"], ["-g3"]):
            self.assertFalse(wide.native.gate.options(flags+extra))


if __name__ == "__main__":
    unittest.main()
