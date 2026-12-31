# SPDX-License-Identifier: GPL-3.0-or-later
import unittest

import members


def record(name,data):
    raw = name.ljust(16,b" ")+b" "*32+str(len(data)).encode().ljust(10,b" ")+b"\x60\n"
    return raw+data+(b"\n" if len(data)%2 else b"")


HEAD = b"!<arch>\n"
A = b"a.o",b"\x7fELFfirst"
B = b"some_long_object_name.cpp.o",b"\x7fELFsecond"
C = b"another_long_object_name.cpp.o",b"\x7fELFthird"
TABLE = B[0]+b"/\n"+C[0]+b"/\n"
OFF = b"/%d"%(len(B[0])+2)
RAW = (HEAD+record(b"/",b"index")+record(b"//",TABLE)+record(A[0]+b"/",A[1])
       +record(b"/0",B[1])+record(OFF,C[1]))


class Members(unittest.TestCase):
    def test_complete_and_ordered(self):
        self.assertEqual(members.match(RAW,[A,B,C]),3)
        self.assertEqual(members.match(HEAD+record(A[0]+b"/",A[1]),[A]),1)

    def test_reject_missing_extra_wrong(self):
        for data in ([A,B],[A,B,C,C],[A,C,B],[(A[0],B[1]),B,C],[]):
            with self.assertRaises(ValueError):
                members.match(RAW,data)

    def test_reject_ambiguous(self):
        for data in (b"!<thin>\n",RAW[:-1],RAW+b"x",HEAD+record(b"/0",B[1]),
                     RAW+record(b"/0",B[1]),RAW.replace(b"/0 ",b"/1 "),
                     RAW.replace(b"\x7fELF",b"nope")):
            with self.assertRaises(ValueError):
                list(members.objects(data))


if __name__=="__main__":
    unittest.main()
