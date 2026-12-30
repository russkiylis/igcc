#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Private miniature stores for exercising the feature lookup, without a compiler."""
from collections import Counter
from contextlib import chdir
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import measure_lookup as m
from check_lookup import validate

OLD = b"#define QT_FEATURE_datestring 1\n"
NEW = b"#define QT_FEATURE_datestring -1\n"


class Replay(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory(dir=m.HERE))
        self.enterContext(chdir(folder))
        self.enterContext(patch.multiple(m.slots,BEFORE=m.digest(OLD),AFTER=m.digest(NEW)))
        header = Path("qtcore-config.h")
        header.write_bytes(OLD)
        Path("common.h").write_bytes(b"constexpr int x=1;\n")
        self.tool = SimpleNamespace(header=header,output=Path("never.o"),
            tool=SimpleNamespace(env={"LC_ALL":"C"},identities={"compiler":"fixture"}),
            command=lambda src,trace:["fixture",src.name,trace])
        self.sources = tuple(map(Path,("a.cpp","b.cpp","c.cpp","d.cpp","e.cpp")))
        self.cache = m.Slots(Path("slots"),create=True)
        index,rows = {},{}
        origin = (header.stat().st_dev,header.stat().st_ino)
        for src,seq in zip(self.sources,("d","d","du","dd",""),strict=True):
            src.write_bytes(b'#include "qtcore-config.h"\n#include "common.h"\n')
            name = src.name.encode()
            visits = seq.count("d")
            Path("events").write_bytes(b"regions 1\n"+(b"f %d %d %d\n"%(*origin,len(OLD)))*visits
                                       +b"end %d 0\n"%visits)
            Path("features.log").write_bytes(b"features 1\n"+b"".join(
                b"%s %d %d QT_FEATURE_datestring\n"%(op.encode(),*origin) for op in seq)
                +b"end %d\n"%len(seq))
            queries = [b"h"+name,b"hqtcore-config.h",b"hcommon.h",b"hshadow.h",b"inewdir",
                       b"pqtcore-config.h.gch"]
            Path("search").write_bytes(b"\0".join([b"lookups 1",*queries,b"end 6",b""]))
            product = b"output for "+name
            dep = b"file.o: "+name+b" qtcore-config.h common.h\n"
            result = (0,b"",product,dep) if seq else (1,b"No such file or directory",None,None)
            pin,summary = self.cache.publish(self.tool,src,result,True)
            index[m.slots.action(self.tool,src)] = pin
            rows[src.name] = dict(decision=summary["rule"],
                                  final=dict(output=m.digest(product),deps=m.digest(dep)))
        self.cache.commit(dict(format=1,lookup=index))
        header.write_bytes(NEW)
        self.index = self.cache.load()["lookup"]
        self.data = dict(rows=rows)

    def check(self):
        return m.ordinary(self.cache,self.tool,self.sources,self.index,self.data)

    def call(self,mode="shared",frozen=True,**options):
        return m.replay(self.cache,self.tool,self.sources,self.index,mode,frozen=frozen,**options)[0]

    def test_exact_results_counts_and_order(self):
        expected = self.check()
        self.assertEqual([r[0] for r in expected.values()],
                         ["candidate","candidate","observed","visit-count","missing-header"])
        for name,(decision,payload) in expected.items():
            if decision=="candidate":
                self.assertEqual(self.cache.get(payload[0]),b"output for "+name.encode())
                self.assertIn(name.encode(),payload[1])
        inputs = {}
        for mode in m.MODES:
            inputs[mode] = []
            counts = Counter()
            got = self.call(mode,counts=counts,checks=inputs[mode])
            self.assertEqual(got,tuple(expected.values()))
            self.assertEqual(counts["read"],6 if mode=="ordinary" else 4)
            self.assertEqual(counts["negative_stat"],6 if mode=="ordinary" else 3)
        self.assertEqual(inputs["ordinary"],inputs["shared"])
        self.assertEqual(len(inputs["shared"]),2)
        self.assertFalse(self.tool.output.exists())
        self.assertFalse(Path("file.d").exists())

    def test_freeze_required(self):
        for bad in (False,None,1):
            with self.assertRaises(ValueError):
                self.call(frozen=bad)

    def test_reset_between_calls(self):
        first = self.call()
        for path,create,remove in ((Path("shadow.h"),Path.touch,Path.unlink),
                                   (Path("newdir"),Path.mkdir,Path.rmdir)):
            create(path)
            for mode in m.MODES:
                with self.assertRaisesRegex(ValueError,"late rejection"):
                    self.call(mode)
            remove(path)
            self.assertEqual(first,self.call())

    def test_change_after_group(self):
        self.call()
        Path("common.h").write_bytes(b"constexpr int x=2;\n")
        with self.assertRaisesRegex(ValueError,"late rejection"):
            self.call()

    def test_changed_command(self):
        self.call()
        self.tool.tool.env["LC_ALL"] = "different"
        with self.assertRaises((KeyError,FileNotFoundError)):
            self.call()

    def test_new_pch(self):
        self.call()
        Path("qtcore-config.h.gch").touch()
        for mode in m.MODES:
            with self.assertRaisesRegex(ValueError,"PCH"):
                self.call(mode)

    def test_invalid_product(self):
        pin = self.check()["a.cpp"][1][0]
        m.slots.shard(self.cache.blobs,pin).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError,"corrupt content"):
            self.check()

    def test_changed_payload_stops_measurement(self):
        baseline = tuple(self.check().values())
        real = m.replay
        def changed(*args,**kwargs):
            results,times = real(*args,**kwargs)
            if "counts" not in kwargs:
                # Preserve the decision, substitute another command's payload.
                results = (results[1],*results[1:])
            return results,times
        with patch.object(m,"replay",changed):
            with self.assertRaisesRegex(ValueError,"timed decisions or payloads"):
                m.benchmark(self.cache,self.tool,self.sources,self.index,baseline,2,frozen=True)


class Evidence(unittest.TestCase):
    def test_public_report(self):
        data = json.loads((m.HERE/"mac.json").read_bytes())
        validate(data,m.ROOT/"featuredates/mac.json.gz")
        self.assertEqual((data["target"],data["attempted"],data["timed"],data["inspected"]),(47,46,45,40))
        self.assertEqual(data["counts"]["ordinary"]["read"],18481)
        self.assertEqual(data["counts"]["shared"]["read"],578)
        self.assertEqual(data["summary"]["lookup_ns"]["shared_lower"],6)

    def test_bad_measurements(self):
        data = json.loads((m.HERE/"mac.json").read_bytes())
        for issue in ("parent","script","payload","count","order","clock","timing","scope","skip"):
            changed = deepcopy(data)
            if issue=="parent":
                changed["parent"] = "0"*64
            elif issue=="script":
                changed["scripts"]["shared"] = "0"*64
            elif issue=="payload":
                changed["evidence"] = "0"*64
            elif issue=="count":
                changed["counts"]["shared"]["read"] += 1
            elif issue=="order":
                changed["samples"][0]["order"].reverse()
            elif issue=="clock":
                changed["samples"][0]["ordinary"]["lookup_ns"] += 1
            elif issue=="timing":
                changed["summary"]["inspect_ns"]["paired_ratio"] = 0
            elif issue=="scope":
                changed["scope"] = "build"
            elif issue=="skip":
                changed["timed"] -= 1
            with self.subTest(issue=issue),self.assertRaises(ValueError):
                validate(changed,m.ROOT/"featuredates/mac.json.gz")


if __name__=="__main__":
    unittest.main()
