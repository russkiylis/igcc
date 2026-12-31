# SPDX-License-Identifier: GPL-3.0-or-later
from contextlib import ExitStack
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import precompute as fast
from precompute import canonical, digest, h, need


class Cache:
    def __init__(self):
        self.items = {}
        self.state = {"kind": h.KIND, "entries": {}}

    def load(self):
        return deepcopy(self.state)

    def put(self, data):
        key = digest(data)
        self.items[key] = data
        return key

    def get(self, key):
        result = self.items[key]
        need(digest(result) == key, "corrupt data")
        return result


class FastChecks(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(TemporaryDirectory())).resolve()
        self.header, self.binary = root/"config.h", root/"inputs"
        self.original = b"#define QT_FEATURE_A 1\n#define QT_FEATURE_B 1\n"
        self.header.write_bytes(self.original)
        self.binary.write_bytes(b"checker-1")
        self.names = (root/"a.cpp", root/"b.cpp")
        self.test = SimpleNamespace(header=self.header, target=lambda *a, **kw: b"ok")
        self.store = c = Cache()
        self.generation = digest(canonical(c.state))
        self.product = c.put(b"\x7fELFx")
        self.meta = dict(kind=fast.KIND, generation=self.generation, checker=digest(b"checker-1"),
                         selected=c.put(self.original), stamp=digest(b"pinned"),
                         request=c.put(fast.packed(self.header, {bytes(self.header), b"/a/../b"})),
                         entries={s.name:[self.product, c.put(b"file.o: "+bytes(s)+b"\n"),
                                          ["QT_FEATURE_A"] if i==0 else []]
                                  for i, s in enumerate(self.names)})
        self.anchor = c.put(canonical(self.meta))
        stack.enter_context(patch.object(h, "action", lambda test, src: src.name))
        self.signature = stack.enter_context(patch.object(fast,"signature",return_value=digest(b"pinned")))

    def choose(self, **kwargs):
        return fast.choose(self.store, self.test, self.names, self.generation,
                           self.anchor, self.binary, **kwargs)

    def count(self, n):
        decisions, data = self.choose(frozen=True)
        self.assertEqual(len(decisions), 2)
        self.assertEqual(sum(bool(v[1]) for v in decisions.values()), n)
        if n:
            self.assertEqual(data.get(self.product), b"\x7fELFx")
        self.assertEqual(data.size, 5 if n else 0)

    def test_shortcut(self):
        possible = lambda: fast.possible(self.store, self.header, self.anchor)
        self.assertTrue(possible())
        for key, allowed in [(b"QT_FEATURE_A", True), (b"QT_FEATURE_B", False)]:
            self.header.write_bytes(h.flip(self.original, key))
            self.assertIs(possible(), allowed)
        self.header.write_bytes(b"unknown")
        self.assertFalse(possible())
        self.header.write_bytes(self.original)
        del self.store.items[self.meta["selected"]]
        self.assertFalse(possible())
        del self.store.items[self.anchor]
        self.assertFalse(possible())
        self.signature.assert_not_called()

    def test_proof_with_no_matching_future_input(self):
        self.count(2)
        self.header.write_bytes(h.flip(self.original, b"QT_FEATURE_A"))
        self.count(1)
        self.header.write_bytes(h.flip(self.original, b"QT_FEATURE_B"))
        self.count(0)
        self.header.write_bytes(b" /* unrelated */\n"+self.original)
        self.count(0)
        self.assertEqual(self.signature.call_count, 3)

    def test_no_guard_or_wrong_helper(self):
        self.assertTrue(all(not p for _, p in self.choose()[0].values()))
        self.binary.write_bytes(b"checker-2")
        self.count(0)
        self.signature.assert_not_called()

    def test_any_corruption_loses_every_hit(self):
        before = deepcopy(self.store.items)
        for k in before:
            with self.subTest(item=k):
                self.store.items[k] += b"x"
                self.count(0)
                self.store.items[k] = before[k]
        self.store.state["format"] = 9
        self.count(0)

    def test_changed_input_or_failed_checker(self):
        self.signature.return_value = digest(b"modified")
        self.count(0)
        self.signature.side_effect = fast.subprocess.TimeoutExpired("checker", 1)
        self.count(0)
        self.signature.side_effect = None
        self.signature.return_value = digest(b"pinned")
        with patch.object(fast, "MAX_LIVE", 4):
            self.count(0)

    def test_raw_paths(self):
        self.assertEqual(fast.packed("/z", {b"/z", b"/a/../b", b"/a//b"}),
                         fast.MAGIC + b"/z\x00/a/../b\x00/a//b\x00/z\x00")
        for path in (b"../x", b"", b"/z\x00x", b"/"+b"a"*4096):
            with self.assertRaises(ValueError):
                fast.packed("/z", {path, b"/z"})

    def test_history_is_the_same_predicate(self):
        events = b"f 42 1 12\n"
        logs = {"events": events, "features.log": b"events"}
        stream = {b"A": [("d", (42, 1))], b"B": [("d", (42, 1)), ("n", (1, 2))]}
        with patch.object(h.m.slots, "regions"), patch.object(h.m.slots, "parse", return_value=stream):
            keys = [b"A", b"B", b"C"]
            found = fast.permitted(keys, (42, 1), 12, logs)
            self.assertEqual(found, ["A"])
            self.assertEqual(fast.permitted(keys, (42, 1), 13, logs), [])


if __name__ == "__main__":
    unittest.main()
