#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from unittest import main,TestCase
from types import SimpleNamespace
from predict import agreement,Input,predict
from tokens import edits


class Predictions(TestCase):
    def test_only_original_function(self):
        v=Input((7,1,11),"return_expr",19,"From")
        other=Input((7,2,11),"return_expr",20,"To")
        env=SimpleNamespace(codes={},before={(1,11):[v],(2,11):[other]})
        change,=edits(b"return S::From;",b"return S::To;")
        items=[(change,v,(16,19,"var_decl"))]
        expected,records=predict(env,items)
        self.assertEqual(records,[(7,1,11,16,19,20,0,0)])
        reply=Input((7,1,11),"return_expr",20,"To")
        agreement({(1,11):[reply]},expected)
        for result in ([],[other],[reply,reply],[v],[Input((7,1,11),"return_expr",21,"To")]):
            with self.assertRaises(ValueError):
                agreement({(1,11):result},expected)
        env.before[(3,11)]=[Input((7,3,11),"return_expr",21,"To")]
        with self.assertRaises(ValueError):
            predict(env,items)
        env.before={(3,11):[Input((8,3,11),"return_expr",20,"To")]}
        with self.assertRaises(ValueError):
            predict(env,items)


if __name__=="__main__":
    main()
