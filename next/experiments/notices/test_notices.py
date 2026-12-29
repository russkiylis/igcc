#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Differential tests of the preflight and the C++ notice comparator."""
from pathlib import Path
import random
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase,main

from generate import generate
from reach import COPY,HERE,marker,normalize

MOCK=r"""
#include <cstdio>
#include <cstring>
#include <vector>
using uchar=unsigned char;
#include "notice.inc"

static std::vector<uchar> read_buffer ()
{
  unsigned a=std::getchar ();
  unsigned b=std::getchar ();
  if (a>255 || b>255) return {};
  size_t size=a*256+b;
  std::vector<uchar> result(size+1);
  if (fread (result.data(),1,size,stdin)!=size) return {};
  return result;
}

int main ()
{
  for (;;)
    {
      auto a=read_buffer ();
      if (a.empty()) return feof (stdin) ? 0 : 1;
      auto b=read_buffer ();
      if (b.empty()) return 2;
      bool left=igcc_same_notices (a.data(),a.size()-1,b.data(),b.size()-1);
      bool right=igcc_same_notices (b.data(),b.size()-1,a.data(),a.size()-1);
      if (left!=right) return 3;
      putchar (left ? '1' : '0');
    }
}
"""


def pairs():
    one=COPY+b"1991 Company\n"
    other=COPY+b"2026 Elsewhere\n"
    tail=b"// constant\n\n"
    for post in (b"",tail):
        for head in (b"",one,tail):
            for value in (one,other,other+b"\n",b"",COPY+b"\n",COPY+b"a"*82+b"\n",COPY+b"a"*83+b"\n",
                          COPY+b"trailing \n",COPY+b"?\n",COPY+b"a\\\n",COPY+b"\t\n",b"// unrelated\n"):
                yield head+one+post,head+value+post
    rng=random.Random(1088)
    for _ in range(4096):
        baseline=rng.choice((one,other,one+tail,other+tail,tail+one))
        x=bytearray(baseline)
        pos=rng.randrange(len(x)-1)
        x[pos]=rng.randrange(256)
        # The real caller rejects control bytes, missing comment markers
        # and directive syntax before reaching this comparison.
        if b"\x01" not in x:
            yield baseline,bytes(x)


class Notices(TestCase):
    def test_raw(self):
        self.assertFalse(marker(COPY+b"x"*83))
        self.assertTrue(marker(COPY+b"x"*82))
        self.assertNotEqual(normalize(b"\n"),normalize(b""))
        self.assertNotEqual(normalize(COPY+b"a\n"),normalize(b"// ordinary\n"))
        self.assertEqual(normalize(COPY+b"a\n"),normalize(COPY+b"abc\n"))
        with self.assertRaises(ValueError):
            generate(b"unrecognized compiler")

    def test_cpp(self):
        expected=bytearray()
        data=bytearray()
        for a,b in pairs():
            for item in (a,b):
                data+=len(item).to_bytes(2,"big")+item
            expected+=b"1" if normalize(a)==normalize(b) else b"0"
        self.assertGreater(len(expected),4096)
        with TemporaryDirectory() as tmp:
            test=Path(tmp)/"compare.cc"
            test.write_text(MOCK)
            exe=Path(tmp)/"compare"
            subprocess.run(["c++","-std=c++17","-Wall","-Wextra","-Werror","-O2",
                            "-I",HERE,test,"-o",exe],check=True)
            self.assertEqual(subprocess.check_output([exe],input=data,timeout=12),bytes(expected))


if __name__=="__main__":
    main()
