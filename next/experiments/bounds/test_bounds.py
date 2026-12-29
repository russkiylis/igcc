#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase,main
from observe_bounds import incompatible,traces,source,micro,transform,edits
from find_sites import scan


class Bound(TestCase):
    def test_ordered_literals(self):
        left=["lt_expr","32s:var_decl","32s:#2"]
        right=["le_expr","32s:ssa_name","32s:#1"]
        self.assertTrue(incompatible(left,right))
        self.assertTrue(incompatible(["lt_expr","32s:parm_decl","32s:call_expr"],right))
        self.assertTrue(incompatible(["gt_expr","64u:#wide","64u:var_decl"],right))
        self.assertFalse(incompatible(["eq_expr",*left[1:]],["ne_expr",*right[1:]]))
        self.assertFalse(incompatible(["lt_expr","32s:parm_decl","32s:call_expr"],
                                      ["ge_expr","32s:ssa_name","32s:ssa_name"]))

    def test_ambiguity_is_preserved(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)
            c="C 27 4 8 lt_expr 32s:var_decl 32s:#2\n"
            g="G 27 4 8 le_expr 32s:ssa_name 32s:#1\n"
            (path/"bounds").write_text(c+g+g)
            self.assertEqual(len(traces(path)[27,4,8]["G"]),2)

    def test_sources(self):
        self.assertIn(b"DECL_DISREGARD_INLINE_LIMITS",source())
        self.assertIn(b"DECL_DECLARED_CONSTEXPR_P",source())
        self.assertEqual(len(micro()),12)
        for data in micro().values():
            entry,=scan(data,{})
            self.assertEqual(edits(data,transform(data,entry)),[entry])


if __name__=="__main__":
    main()
