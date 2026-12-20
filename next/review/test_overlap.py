# SPDX-License-Identifier: GPL-3.0-or-later
from unittest import TestCase, main
from overlap import LEVELS, analyze, summarize


def unit(prefix=b"", macro=b"A", inner=b"int b;", outer=b"int a;"):
    text = (b'# 0 "main.cpp"\n# 0 "<built-in>"\n#define X '+macro+b'\n# 1 "main.cpp"\n'
            + prefix + b'\n# 1 "a.h" 1 3\n' + outer + b'\n# 1 "b.h" 1\n' + inner +
            b'\n# 3 "a.h" 2 3\n# 4 "main.cpp" 2\n')
    return analyze(text.splitlines(keepends=True))


class Overlap(TestCase):
    def duplicates(self, **changes):
        s = summarize({"a": unit(), "b": unit(**changes)})
        self.assertEqual(s["header_bytes"], 28)
        return [s["levels"][k]["duplicate_bytes"] for k in LEVELS]

    def test_nested(self):
        self.assertEqual(self.duplicates(), [14]*4)
        self.assertEqual(self.duplicates(inner=b"int c;"), [7, 0, 0, 0])
        self.assertEqual(self.duplicates(outer=b"int c;"), [7, 7, 7, 0])
        self.assertEqual(self.duplicates(macro=b"B"), [14, 14, 0, 0])
        self.assertEqual(self.duplicates(prefix=b"int z;"), [14, 14, 14, 0])

    def test_once_per_translation_unit(self):
        a = unit()
        a["rows"] *= 3
        self.assertEqual(summarize({"a": a})["levels"]["own"]["duplicate_bytes"], 0)
        self.assertEqual(summarize({"a": a, "b": unit()})["levels"]["own"]["duplicate_bytes"], 14)

    def test_empty_include_and_main(self):
        doc = analyze([b'# 1 "guard.h" 1\n', b"#define GUARD\n", b'  \n', b'# 9 "a.cpp" 2\n', b'int x;\n'])
        self.assertEqual(doc, dict(rows=[], main=7, directives=1))

    def test_unbalanced_markers(self):
        for marker in (b'# 2 "x" 2\n', b'# 1 "x" 1\n', b'# 1 "x" 1 2\n'):
            with self.assertRaises(ValueError):
                analyze([marker])


if __name__ == "__main__":
    main()
