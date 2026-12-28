#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

import qt_guards as g


def sample(name="a", guard="A_H", banner="", token="<Q/a>", flags="", folder="group"):
    path = Path(g.qt.SRC)/"module"/folder/(name+".cpp")
    out = f"{folder}/{name}.cpp.o"
    row = dict(file=str(path), directory="/build", output=out,
               command=f"/usr/bin/g++ -O2 {flags} -o {out} -c {path}")
    source = f'{banner}#include "{name}.h"\nint x;\n'.encode()
    header = f"#ifndef {guard}\n#define {guard}\n#include {token}\n#endif\n".encode()
    return row, g.header_pair(path, source, header)


class Guards(unittest.TestCase):
    def test_only_adjacent_and_matching(self):
        src = b'#include "a.h"\nint x;\n'
        h = b'#ifndef A_H\n#define A_H\n#include "common.h"\n#endif\n'
        pair = g.header_pair(Path("a.cpp"), src, h)
        self.assertEqual(pair[0], '"common.h"')
        self.assertEqual(pair[2:], [3, src.index(b"int"), h.index(b"#endif")])
        for outer, inner in ((src, h.replace(b"A_H", b"B_H", 1)), (src, h.replace(b"A_H", b"9_H")),
                             (src, h.replace(b'"common.h"', b"HEADER")), (src, h.replace(b'"', b"<")),
                             (src, h.replace(b"common", b"../common")), (src, h.replace(b"A_H", b"A_H 1")),
                             (src.replace(b"a.h", b"b.h"), h), (src, h[:pair[4]]), (b"\n"*g.LIMIT+src, h)):
            self.assertIsNone(g.header_pair(Path("a.cpp"), outer, inner))

    def test_three_levels_and_isolation(self):
        rows, pairs = zip(sample(), sample("b", "B_H"), sample("c", "LONG_H"),
                          sample("d", banner="// different\n"), sample("e", token='"Q/a"'),
                          sample("f", flags="-fcf-protection=full"), sample("g", folder="other"),
                          sample("h", flags="-fno-such-flag"))
        entries = [[i, *p] for i,p in enumerate(pairs)]
        levels = g.group(rows, entries)
        self.assertEqual([sorted([v for v in d.values() if len(v)>1]) for d in levels.values()],
                         [[[0,1,2,3]], [[0,1,2]], [[0,1]]])
        with self.assertRaises(ValueError):
            g.group(rows, entries + [entries[-1]])
        with self.assertRaises(ValueError):
            g.group(rows, [[0, '"x/../q"', *entries[0][2:]]])
        # "later" counts starts per group, irrespective of command database order.
        times = {"igcc":{r["output"]:[10-i, 20] for i,r in enumerate(rows)}}
        self.assertEqual(g.metrics(rows, times, levels["layout"], 3)["later"],
                         {"commands":1, "ms":{"igcc":10}})
        self.assertFalse(g.metrics(rows, times, levels["extent"], 3)["groups"])

    @unittest.skipUnless(shutil.which("c++"), "needs a C++ preprocessor")
    def test_identical_layout_can_read_the_guard(self):
        with TemporaryDirectory() as td:
            p = Path(td)
            (p/"common.h").write_text("#if defined(A_H)\nusing T = int;\n#else\nusing T = char;\n#endif\n")
            pairs, code = [], []
            for name, guard in (("a","A_H"), ("b","B_H")):
                source = p/(name+".cpp")
                header = p/(name+".h")
                source.write_text(f'#include "{name}.h"\nT v;\n')
                header.write_text(f'#ifndef {guard}\n#define {guard}\n#include "common.h"\n#endif\n')
                pairs.append(g.header_pair(source, source.read_bytes(), header.read_bytes()))
                code.append(subprocess.check_output(["c++", "-E", "-P", "-nostdinc", source]))
            self.assertIsNotNone(pairs[0])
            self.assertEqual(*pairs)
            self.assertIn(b"using T = int;", code[0])
            self.assertIn(b"using T = char;", code[1])

    def test_flags_and_duplicate_commands(self):
        row, pair = sample()
        for flags in ("-MD", "@flags", "-D -fcf-protection=full", "-include extra.h", "-flto"):
            self.assertIsNone(g.options(sample(flags=flags)[0]))
        self.assertTrue(all(not d for d in g.group([row, row], [[0,*pair]]).values()))


if __name__ == "__main__":
    unittest.main()
