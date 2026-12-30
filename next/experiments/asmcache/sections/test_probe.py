# SPDX-License-Identifier: GPL-3.0-or-later
from types import SimpleNamespace
from unittest import TestCase, main
import probe as p


class Intervals(TestCase):
    def setUp(self):
        self.start = b"prefix"
        self.gap = b"\t.section\t.rodata\n"
        self.base = SimpleNamespace(assembly=b"XY" + self.gap + b"Zend",
                                    index=[(0, 1), (1, 2), (20, 21)])
        self.stats = dict(first_skipped=2, new_cut=6, omitted=2, discarded=dict(equal=True))
        self.raw = self.start + self.gap + p.POISON + b"end"

    def test_byte_exact(self):
        r = p.compare(self.base, self.raw, b"2 6\n3 24\n", self.stats)
        self.assertIsNone(r["first"])
        self.assertEqual(r["counts"], {"same": 2})

    def test_directive(self):
        self.stats["discarded"]["equal"] = False
        r = p.compare(self.base, self.raw.replace(self.gap, b""), b"2 6\n3 6\n", self.stats)
        self.assertEqual(r["first"]["kind"], "missing_rodata")
        self.assertEqual(r["first"]["after"], 2)

    def test_shift_across_boundary(self):
        # Even identical concatenated bytes fail when individual gaps disagree.
        r = p.compare(self.base, self.raw, b"2 6\n3 23\n", self.stats)
        self.assertIsNotNone(r["first"])

    def test_marks(self):
        for log in (b"", b"2 6\n3 25", b"2 6\n3 4", b"1 6\n3 6", b"2 5\n3 6"):
            with self.assertRaises(ValueError):
                p.compare(self.base, self.raw, log, self.stats)

    def test_reader(self):
        images = {k:p.generate(k,{3,5}) for k in p.MODES}
        self.assertEqual(len(set(images.values())), 4)
        self.assertIn(b"in_section = nullptr;", images["forget"])
        self.assertIn(b"case 3:", images["pool"])
        self.assertIn(b"case 5:", images["pool"])
        self.assertEqual(p.digest(images["forget"]),
                         "61331ed60785dd4d885fc5283625d771f52064eb208eb1848f3034446b424657")
        for data in images.values():
            self.assertIn(b"guard partial assembly", data)
        for bad in (None,(),{0},{True},{-1},{"3"},{1000001}):
            with self.assertRaises(ValueError):
                p.generate("pool",bad)

    def test_selection(self):
        a = b"\t.long\t.LC4\n"
        b = b".LC4:\n\t.long\t4\n"
        c = b".LC99:\n"
        # A reference and a label that falls in a gap must both be ignored.
        self.base.assembly = a+c+b+c+a
        size = len(a)+len(c)
        self.base.index=[(0,len(a)),(size,size+len(b)),(size+len(b)+len(c),len(self.base.assembly))]
        self.assertEqual(p.constants(self.base,0),{2})
        for through in (1,2):
            with self.assertRaises(ValueError):
                p.constants(self.base,through)

    def test_projection(self):
        marks = b"2 6 6\n3 24 25\n"
        data = self.start+self.gap+b"Z"+p.POISON+b"end"
        reduced, rows, proof = p.project(self.base,data,marks,self.stats,{3})
        self.assertEqual((reduced,rows),(self.raw,b"2 6\n3 24\n"))
        self.assertEqual((proof["compiled"],proof["skipped"],proof["bytes"]),(1,1,1))
        self.assertIsNone(p.compare(self.base,reduced,rows,self.stats)["first"])
        self.assertTrue(p.anchored.tail(self.base,reduced,dict(self.stats,old_cut=1))["equal"])
        _, _, changed = p.project(self.base,data.replace(b"Z",b"X"),marks,self.stats,{3})
        good = p.compare(self.base,reduced,rows,self.stats)
        self.assertTrue(p.accepted(dict(self.stats,pool=proof),good))
        self.assertFalse(p.accepted(dict(self.stats,pool=changed),good))
        self.assertEqual(changed["first"]["index"],3)
        self.assertEqual(p.category(b".LC752:",b".LC333:"),"LC-LC")
        self.assertEqual(p.category(b".LFB222:",b".LFB111:"),"LFB-LFB")
        self.assertTrue(p.accepted(self.stats,good))
        self.assertFalse(p.accepted(self.stats,dict(good,differences={"LC-LC":1})))
        for bad in (marks[:-4],marks[::-1],b"2 6 6\n3 24 24\n",b"2 6 6\n3 3 4\n",
                    b"2 6 6\n3 24 26\n",b"2 6 6\n3 24 25\n4 25 25\n"):
            with self.assertRaises(ValueError):
                p.project(self.base,data,bad,self.stats,{3})
        for frames in ({2},{3,4},set()):
            with self.assertRaises(ValueError):
                p.project(self.base,data,marks,self.stats,frames)


if __name__ == "__main__":
    main()
