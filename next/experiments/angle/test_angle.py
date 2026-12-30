#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise exactly the native recognizer and the staged planner on the same bytes."""
from itertools import product
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase,main

import angle_build as p


def planner():
    module={}
    exec(compile(p.plan(p.assemble.contents()["plan.py"]),"<extended plan>","exec"),module)
    return module["INNER"]


def scan():
    start=b"#pragma once\n"
    good=[b"<A>",b"<QMetaType>",b"<QtCore/qmetatype.h>",b"<a/b/c.h>",b"<_1/A-B>"]
    bad=[b"<.>",b"<../p.h>",b"<A/../b>",b"<A//b>",b"<a/>",b"</a>",b"<a> ",b"<a..b>",
         b"<a\\b>",b"</>",b"<a/*b*/c>",b"<A\tB>",b"<A?>",b"<>",b"<a\x00>",b"<a\xff>"]
    for name in good+bad:
        line=b"#include "+name+b"\n"
        m=planner().match(start+line)
        if (m is not None)!=(name in good):
            raise ValueError(name)
    for a in (good+bad):
        yield b"#include "+a+b"\n"
    for n in range(5):
        for chars in product(b"a_/-.\x00\xff?:1",repeat=n):
            yield b"#include <"+bytes(chars)+b">\n"


class Lines(TestCase):
    def test_cross_language(self):
        source = r"""
#include <cstring>
#include <cstdio>
#include "angle.h"
int main() {
  unsigned char data[8192];
  unsigned char size[2];
  while (fread(size,1,2,stdin)==2) {
    size_t n = size[0]*256u+size[1];
    if (n>sizeof data || fread(data,1,n,stdin)!=n) return 1;
    putchar(igcc_angle_include(data,n));
  }
}
"""
        rule = planner()
        def accept(line):
            prefix=b"#pragma once\n"
            match=rule.fullmatch(prefix+line)
            return bool(match)
        lines = list(scan())
        lines.extend([b"", b"\n", b"#include <a>", b"#include <a>\r\n", b"#include  <A>\n"])
        encoded=b"".join(len(s).to_bytes(2,"big")+s for s in lines)
        with TemporaryDirectory() as tmp:
            tool = Path(tmp)/"angle"
            subprocess.run([os.environ.get("CXX","c++"),"-std=c++17","-I",str(p.HEADER.parent),"-O2",
                            "-Wall","-Werror","-x","c++","-","-o",tool],input=source.encode(),check=True)
            actual=subprocess.check_output([tool],input=encoded)
        self.assertEqual(len(actual),len(lines))
        for item,value in zip(lines,actual,strict=True):
            self.assertEqual(value,accept(item),item)

    def test_keep_original_quoted(self):
        rule = planner()
        for item in (b'"local.h"',b'"common.hpp"'):
            self.assertIsNotNone(rule.match(b"// A\n#pragma once\n\n#include "+item+b"\nint x;"))
        for item in (b'"../nested.h"',b'"alt/nested.h"',b'MACRO'):
            self.assertIsNone(rule.match(b"#pragma once\n#include "+item+b"\n"))

    def test_stage(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)/"trial"
            p.stage(root)
            for f in (p.ROOT/"compiler/lab5").rglob("*.cc"):
                name=f.relative_to(p.ROOT)
                fresh=(root/name).read_bytes()
                if str(name)==p.LEX:
                    self.assertEqual(fresh.count(b"igcc_angle_include ("),2)
                else:
                    self.assertEqual(fresh,f.read_bytes())
        with self.assertRaises(ValueError):
            p.changed(b"")
        with self.assertRaises(ValueError):
            p.plan(b"")


if __name__=="__main__":
    main()
