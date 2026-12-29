#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from unittest import TestCase,main
from find_sites import scan,transform
from semantic import Input,edits


class Sites(TestCase):
    def test_filters_and_byte_offsets(self):
        source=(b"// if (i > a)\n" b"  for ( int i = 0; i <= n; ++i)\n"
                b"#if X == 1\n" b"  return A::X;\n" b"  return A::Y;\n"
                b"  if (n == 3 && a == b)\n" b"  z = x >= n;\n")
        facts={(4,13):[Input((19,4,13),"return_expr",5,"X")],
               (5,13):[Input((19,5,13),"return_expr",6,"Y")]}
        found=scan(source,facts)
        self.assertEqual([x.line for x in found],[2,4,5,7])
        self.assertEqual([x.after for x in found],[b"<",b"Y",b"X",b">"])
        for x in found:
            self.assertEqual(edits(source,transform(source,x)),[x])

    def test_limited_alternatives(self):
        self.assertFalse(scan(b"return A::X;\n",{}))
        self.assertFalse(scan(b"1 <= 2 // explanation\n",{}))


if __name__=="__main__":
    main()
