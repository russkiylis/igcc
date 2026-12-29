#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
import json
from unittest import TestCase,main
from inline_body import FLAGS,MODES,expanded,inputs,edits
from verify_inline import RESULTS,raw,check


class Inline(TestCase):
    def test_programs(self):
        self.assertEqual(len(FLAGS),4)
        for name in MODES:
            first,second=inputs(name)
            self.assertEqual(len(edits(first,second)),1)
            self.assertIn(b"&allowed",first)
            self.assertEqual(b"always_inline" in first,name in ("force","scoped"))

    def test_guards(self):
        source=expanded()
        for key in (b"DECL_DECLARED_CONSTEXPR_P",b"DECL_IMMEDIATE_FUNCTION_P",
                    b"DECL_DISREGARD_INLINE_LIMITS",b'lookup_attribute("always_inline"'):
            self.assertIn(key,source)

    def test_wrong_program_must_not_be_accepted(self):
        doc=json.loads(raw(RESULTS,"pilot"))
        self.assertEqual(check(doc,False),(4,2,2))
        doc["cases"]["c++20"]["scoped"][0]["result"]=27
        with self.assertRaises(ValueError):
            check(doc,False)


if __name__=="__main__":
    main()
