# SPDX-License-Identifier: GPL-3.0-or-later
"""Real native checks over generated GCC evidence in a disposable directory."""
from contextlib import chdir
from copy import deepcopy
import itertools
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import mixindex as mix
from mixindex import canonical, digest, groups, h
import run_mix as run
from run_mix import g
import verify_mix as check


def setUpModule():
    global original_checker, checker
    temp = TemporaryDirectory()
    unittest.addModuleCleanup(temp.cleanup)
    original_checker, checker = groups.build(Path(temp.name).resolve())


OLD = b"#define QT_FEATURE_one 1\n#define QT_FEATURE_two -1\n"
FIRST = h.flip(OLD, "QT_FEATURE_one")
SECOND = h.flip(OLD, "QT_FEATURE_two")


class Seed(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(chdir(tmp.name))
        root = Path.cwd()
        self.sources = [root/f"unit{i}.cpp" for i in range(6)]
        self.header, self.common, self.missing = [root/name for name in ("config.h", "common.h", "future.h")]
        self.header.write_bytes(OLD)
        self.common.write_bytes(b"int common;\n")
        plan = self.plan = object.__new__(g.Plan)
        plan.tool = SimpleNamespace(ref="control", trial="instrument",
                                    env=dict(PATH="/usr/bin:/bin", LC_ALL="C", TMPDIR=str(root),
                                             SOURCE_DATE_EPOCH="1750000000"),
                                    identities={k:digest(k.encode()) for k in (
                                        "base", "trace", "base_cc1plus", "trace_cc1plus", "assembler")})
        plan.flags, plan.header = h.FIXED, self.header
        plan.outputs = {s:Path("CMakeFiles/demo.dir")/(s.name+".o") for s in self.sources}
        self.store = h.Store(Path("fixture"), create=True)
        stat = self.header.stat()
        device = f"{stat.st_dev} {stat.st_ino}"
        controls = {}
        for i, src in enumerate(self.sources):
            src.write_text(f"int sample{i};\n")
            count = 2 if i == 5 else 1
            events = f"f {device} {len(OLD)}\n"*count
            Path("events").write_text("regions 1\n"+events+f"end {count} 0\n")
            logs = [f"d {device} QT_FEATURE_{key}\n" for key in ("one", "two")]
            if i == 4:
                logs.append(f"u {device} QT_FEATURE_one\n")
            Path("features.log").write_text("features 1\n"+"".join(logs)+f"end {len(logs)}\n")
            seen = [src, self.header] + ([self.common] if i in (1, 2) else [])
            lookup = [b"h"+bytes(p) for p in seen + ([self.missing] if i in (2, 3) else [])]
            Path("search").write_bytes(b"\0".join([b"lookups 1", *lookup, b"end %d"%len(lookup), b""]))
            dep = b"file.o: "+b" ".join(bytes(p) for p in seen)+b"\n"
            obj = b"\x7fELF"+src.name.encode()
            controls[src.name] = [digest(obj), digest(plan.target(src, dep, restore=True))]
            result = self.store.publish(plan, src, (0, b"", obj, dep), True)
            self.assertEqual(result[1]["rule"], "captured")
        self.seal = self.store.seal(plan, self.sources, controls)
        self.anchor, paths, self.roles = mix.build(self.store, plan, self.sources, self.seal,
                                                    checker, frozen=True)
        self.assertEqual((paths, self.roles), (9, 8))

    def query(self, *, frozen=True, sources=None, anchor=None, binary=None, seal=None):
        choices, live = mix.choose(self.store, self.plan, self.sources if sources is None else sources,
                                   seal or self.seal, anchor or self.anchor, binary or checker,
                                   frozen=frozen)
        hits = run.selected(choices)
        for pin, _ in hits.values():
            self.assertEqual(live.get(pin), self.store.get(pin))
        self.assertEqual(live.size, sum(len(self.store.get(pin)) for pin, _ in hits.values()))
        return hits

    def test_mixed(self):
        a, b = self.sources[:2]
        restored = [a, b, self.common]
        old = [(p, p.read_bytes(), p.stat()) for p in restored]
        for header, mask in itertools.product((OLD, FIRST, SECOND, FIRST+b"// edit\n"), range(16)):
            self.header.write_bytes(header)
            for i, (path, raw, st) in enumerate(old):
                path.write_bytes(raw+(b"// updated\n" if (1 << i) & mask else b""))
                # A content change must be caught even with the original mtime.
                os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
            if mask & 8:
                self.missing.write_bytes(b"int future;\n")
            else:
                self.missing.unlink(missing_ok=True)
            slow = h.lookup(self.store, self.plan, self.sources, self.seal, frozen=True)
            self.assertEqual(self.query(), run.selected(slow), (header, mask))

    def test_fail_closed(self):
        self.assertEqual(len(self.query()), 6)
        self.header.write_bytes(FIRST)
        self.assertEqual(list(self.query()), self.sources[:4])
        for params in (dict(frozen=False), dict(frozen=1), dict(sources=self.sources[::-1]),
                       dict(sources=self.sources[:-1]), dict(sources=[self.sources[0]]*6),
                       dict(binary=original_checker), dict(seal=digest(b"other")),
                       dict(anchor=digest(b"missing"))):
            self.assertFalse(self.query(**params))
        with patch.object(mix.fast, "MAX_LIVE", 8):
            self.assertFalse(self.query())
        with patch.object(groups, "run", return_value=b""):
            self.assertFalse(self.query())
        self.header.write_bytes(b"unexpected")
        self.assertFalse(self.query())

    def test_binding_and_product_integrity(self):
        doc = json.loads(self.store.get(self.anchor))
        for key, value in (("roles", doc["roles"][::-1]), ("roles", [[1, 0]]),
                           ("roles", [["ffff", "0"]]), ("request", doc["selected"]),
                           ("baseline", doc["request"]), ("commands", doc["commands"][1:])):
            copy = deepcopy(doc)
            copy[key] = value
            self.assertFalse(self.query(anchor=self.store.put(canonical(copy))))
        item = self.store.load()["entries"][doc["commands"][2]]["parts"]
        get = self.store.get
        def broken(pin):
            if pin == item["product"]:
                raise ValueError("missing product")
            return get(pin)
        with patch.object(self.store, "get", side_effect=broken):
            self.assertFalse(self.query())

    def test_refuse_stale_seed(self):
        for frozen in (False, 1):
            with self.assertRaises(ValueError):
                mix.build(self.store, self.plan, self.sources, self.seal, checker, frozen=frozen)
        self.sources[0].write_text("int replacement;\n")
        with self.assertRaises(ValueError):
            mix.build(self.store, self.plan, self.sources, self.seal, checker, frozen=True)

    def test_body(self):
        original = b"    return m_tokenNumber;\n"
        self.assertNotEqual(original, run.mutate(original))
        for bad in (original*2, b"int sample;"):
            with self.assertRaises(ValueError):
                run.mutate(bad)


class Report(unittest.TestCase):
    def make(self):
        seed = dict(stage="seed", total_ns=80, setup_ns=10, ninja_ns=70, edges=47,
                    hits=0, compiled=47, rules={}, noop=True, lookup_ns=0, link_deps=1,
                    outputs=digest(b"seed"))
        gcc = dict(seed, stage="gcc", outputs=digest(b"edited"))
        index = dict(gcc, stage="index", attempted=True, lookup_ns=3, memory_bytes=0,
                     receipt=check.old.receipt({}))
        del index["rules"]
        selective = dict(index, stage="mix", hits=40, compiled=7, total_ns=23, ninja_ns=13,
                         receipt=digest(b"receipt"), memory_bytes=500)
        rows = dict(gcc=gcc, index=index, mix=selective)
        case = dict(name="mixed", identity=digest(b"new"), expected=selective["receipt"],
                    hits=40, orders=[check.order(0), check.order(1)], rows=[rows, deepcopy(rows)],
                    consumer=check.output("mixed"), changed=3)
        return dict(format=1, code=check.code(original_checker, checker), identity=digest(b"seed"),
                    generation=digest(b"generation"), index=digest(b"index"), mix=digest(b"selective"),
                    paths=7000, groups=100, jobs=12, pairs=2, seed=seed, control=dict(seed, stage="control"),
                    seal_ns=5, index_ns=7, mix_ns=9, cases=[case])

    def test_reject_corruption(self):
        report = self.make()
        args = (original_checker, checker, ["mixed"], 2, 12)
        check.check(report, *args)
        for key, value in (("code", digest(b"other")), ("groups", 0), ("pairs", True),
                           ("jobs", 2), ("seal_ns", -1), ("cases", [])):
            with self.assertRaises(ValueError, msg=key):
                check.check(dict(report, **{key:value}), *args)
        for key, value in (("identity", report["identity"]), ("expected", digest(b"bad")),
                           ("orders", [check.order(0)]*2), ("consumer", check.output("flag")),
                           ("hits", 41), ("changed", 8)):
            with self.assertRaises(ValueError, msg=key):
                case = dict(report["cases"][0], **{key:value})
                check.check(dict(report, cases=[case]), *args)
        for key, value in (("receipt", digest(b"different")), ("outputs", digest(b"different")),
                           ("hits", 39), ("memory_bytes", 0), ("setup_ns", 0),
                           ("noop", False), ("stage", "index"), ("lookup_ns", 0), ("edges", 46)):
            data = deepcopy(report)
            data["cases"][0]["rows"][0]["mix"][key] = value
            with self.assertRaises(ValueError, msg=key):
                check.check(data, *args)
