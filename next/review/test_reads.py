# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the private observer stream without a GCC installation."""
from hashlib import sha256
from io import BytesIO
from unittest import TestCase, main

from overlap import analyze
from reads import parse


def event(tag, value=b""):
    return tag + len(value).to_bytes(4, "little") + value


def trace(body):
    return BytesIO(event(b"S") + body + event(b"F"))


class Reads(TestCase):
    def test_ordinal_includes_empty_visits(self):
        markers = [b'# 1 "<root>/a.h" 1\n', b'# 1 "b.h" 1\n', b'# 3 "<root>/a.h" 2\n',
                   b'# 1 "b.h" 1\n', b'int i;\n', b'# 5 "<root>/a.h" 2\n', b'# 4 "m.cpp" 2\n']
        bodies, expected, seen = [], [], []
        analyze(markers, lambda *k: bodies.append(k), lambda *x: expected.append(x))
        ends = event(b"L")
        b = event(b"E", b"b.h")
        stream = trace(event(b"E", b"/tmp/root/a.h") + b + ends + b +
                       event(b"U", b"UNDEF") + event(b"B", b"__LINE__") + ends +
                       event(b"D", b"M 42") + ends)
        entries, totals = parse(stream, "/tmp/root", lambda *x: seen.append(x))
        self.assertEqual(seen, expected)
        self.assertEqual(totals, {"U": 1, "B": 1, "D": 1})
        self.assertEqual(bodies, [(sha256(b"b.h").hexdigest(), 2)])
        self.assertEqual([v[1] for v in entries.values()], [0, 2, 3])

    def test_nested_change_affects_parent(self):
        def digest(tag, macro):
            stream = trace(event(b"E", b"a") + event(b"E", b"b") + event(tag, macro) +
                           event(b"L") + event(b"L"))
            return parse(stream, "/private")[0][(sha256(b"a").hexdigest(), 1)][0]
        self.assertNotEqual(digest(b"U", b"A"), digest(b"D", b"A"))
        self.assertNotEqual(digest(b"D", b"A 0"), digest(b"D", b"A 1"))

    def test_reject_invalid(self):
        for bad in (BytesIO(), BytesIO(event(b"S") + b"E\xff\xff\xff\xff"),
                    trace(event(b"E")), trace(event(b"L")), trace(event(b"U", b"X")),
                    trace(event(b"E", b"a")), trace(event(b"F")), trace(event(b"S")),
                    BytesIO(event(b"S") + b"E\x01\0\0\0")):
            with self.assertRaises(ValueError):
                parse(bad, "/private")


if __name__ == "__main__":
    main()
