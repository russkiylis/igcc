#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from unittest import TestCase,main
from tokens import edits,changed_code
from pathlib import Path
from tempfile import TemporaryDirectory
from semantic import boundaries,facts,patch,single


class Inputs(TestCase):
    def test_lines(self):
        a=b"for (int i = 0; i <= n; ++i) {\n  return T::Option::All;\n}\n"
        b=a.replace(b"<=",b"<").replace(b"All",b"None")
        x,y=edits(a,b)
        self.assertEqual((x.line,x.kind,x.column,x.before,x.after),(1,"compare",19,b"<=",b"<"))
        self.assertEqual((y.line,y.kind,y.column,y.before,y.after),(2,"member",21,b"All",b"None"))

    def test_no_match(self):
        base=b"return State::On;"
        for change in (b"return Other::On;",b"return State::X + 1;",b"return 7;",base,
                       base+b"\n",b"return test ? State::On : State::Off;",b"return State::Off; // note"):
            with self.assertRaises(ValueError):
                edits(base,change)
        for prefix in (b"#define X ",b"//",b" /* x */",b"\\",b"if (a < b) ",b"\t"):
            with self.assertRaises(ValueError):
                edits(prefix+b"i < n",prefix+b"i >= n")
        for change in (b"a == b",b"a <= c",b"a >  b",b"a >> b",b"a>= b"):
            with self.assertRaises(ValueError):
                edits(b"a < b",change)
        with self.assertRaises(ValueError):
            edits(b"a < b\n"*17,b"a > b\n"*17)

    def test_correlate(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"span"
            path.write_text("C 11 12 13 14 15 16\nG 41 1 3 7 0 ge_expr 14\nF 7 555 775\n"
                            "G 66 2 11 9 35 var_decl 24\nF 9 999 1300\nE 108\n")
            codes,events,pos,n=boundaries(path)
            self.assertEqual((n,pos),(108,{7:(555,775),9:(999,1300)}))
            path.write_text("41 1 3 le_expr 0 le_expr\n66 2 11 return_expr 35 Low\n")
            old=facts(path)
            path.write_text("41 1 3 lt_expr 0 lt_expr\n66 2 11 return_expr 38 High\n")
            new=facts(path)
            changes=edits(b"a <= b\nreturn T::Low;",b"a < b\nreturn T::High;")
            plans=[]
            for e in changes:
                a=single(old[e.line,e.column],"before")
                b=single(new[e.line,e.column],"after")
                lower=single(events[a.key],"gimple")
                plans.append(patch(e,a,b,lower,codes))
                with self.assertRaises(ValueError):
                    patch(e,a,a,lower,codes)
            self.assertEqual(plans,[(41,1,3,7,0,0,14,13),(66,2,11,9,35,38,0,0)])
            with self.assertRaises(ValueError):
                single([a,b],"ambiguous")
            with self.assertRaises(ValueError):
                single([],"unrecognized")

    def test_lowering(self):
        for a,b in (("le","lt"),("ge","gt"),("gt","ge"),("lt","le")):
            self.assertEqual(changed_code("le_expr","lt_expr",a+"_expr"),b+"_expr")
        self.assertEqual(changed_code("ne_expr","eq_expr","eq_expr"),"ne_expr")
        with self.assertRaises(ValueError):
            changed_code("le_expr","lt_expr","eq_expr")


if __name__=="__main__":
    main()
