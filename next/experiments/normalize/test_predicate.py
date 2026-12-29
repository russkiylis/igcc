#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from unittest import TestCase,main
from predicate import EVAL,NEGATE,TOGGLE,normal,plan


class Normalize(TestCase):
    def test_both_branches(self):
        for value in range(-60,61):
            for code,compare in EVAL.items():
                op,limit=normal(code,value)
                for x in range(value-3,value+4):
                    self.assertEqual(compare(x,value),EVAL[op](x,limit))
                if abs(value)<2:
                    continue
                for invert in (False,True):
                    original=(code,"32s:var_decl","32s:#"+str(value))
                    late=(NEGATE[op] if invert else op,"32s:ssa_name","32s:#"+str(limit))
                    changed,updated=plan(original,late)
                    for x in range(value-3,value+4):
                        self.assertEqual(EVAL[TOGGLE[code]](x,value)^invert,EVAL[changed](x,updated))

    def test_refuse(self):
        ref=("lt_expr","32s:var_decl","32s:#10")
        for late in (("le_expr","32s:ssa_name","32s:#10"),
                     ("le_expr","32u:ssa_name","32u:#9"),
                     ("lt_expr","32s:ssa_name","32s:#9"),
                     ("le_expr","32s:#1","32s:#9"),
                     ("le_expr","32s:ssa_name","32s:#wide")):
            with self.assertRaises(ValueError):
                plan(ref,late)


if __name__=="__main__":
    main()
