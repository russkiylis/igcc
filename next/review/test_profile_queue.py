#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from hashlib import sha256
import gzip
import json
import unittest

from profile_queue import analyze,check,looks_like_assignment,profile,RECORD


def item(name,flag="0",path="gcc/test.cc",body=b"example"):
    return (path,"1","1",name,flag,sha256(body).hexdigest())


class Queue(unittest.TestCase):
    def test_signatures(self):
        a=item("over")
        b=item("plain")
        c=item("ambiguous")
        d=item("broken","1")
        e=item("MACRO")
        record={"assignments":[e],"candidates":{"over":[a],"plain":[b],
                "ambiguous":[c,item("ambiguous",path="gcc/other.cc")],"broken":[d],"MACRO":[e]}}
        unit={"name":"one","counts":{"over(int)":1,"over(long)":2,"plain(void*)":3,"ambiguous":4,
              "broken":5,"Class::plain()":6,"f<int>()":7,"MACRO":8,"[outside]":9}}
        r=analyze([unit],record,{b})
        self.assertEqual(r["total"],dict(total=45,outside=9,linked=3,reviewed=3))
        self.assertEqual(len(r["work"]),1)
        with self.assertRaises(ValueError):
            analyze([unit],record,{e})
        # A byte-identical definition in a different file is not a review.
        self.assertEqual(analyze([unit],record,{item("plain",path="gcc/a.cc")})["total"]["reviewed"],0)

    def test_driver_allocator_is_not_cc1plus(self):
        stub=item("ggc_internal_alloc_",path="gcc/ggc-none.cc")
        record={"assignments":[],"candidates":{stub[3]:[stub]}}
        sample={"name":"one","counts":{stub[3]:24,"[outside]":0}}
        r=analyze([sample],record,{stub})
        self.assertEqual(r["work"],[])
        self.assertEqual(r["total"],dict(total=24,outside=0,linked=0,reviewed=0))

    def test_zero_assignment(self):
        line=b"CPP_OPTION (pfile, warning) = 0;"
        row=item("CPP_OPTION",body=line)
        self.assertTrue(looks_like_assignment(b"\t"+line+b" ",row))
        for text in (b"CPP_OPTION () = default;",b"virtual void CPP_OPTION () = 0;",
                     b"CPP_OPTION (p) { return 0; }",b"CPP_OPTION (p) = 1;"):
            self.assertFalse(looks_like_assignment(text,item("CPP_OPTION",body=text)))
        self.assertFalse(looks_like_assignment(line,item("CPP_OPTION")))

    def test_record(self):
        document=json.loads(gzip.decompress(RECORD.read_bytes()))
        check(document)
        result=analyze(profile(),document,set())
        self.assertEqual(result["total"],dict(total=19745,linked=9995,outside=2054,reviewed=0))
        self.assertEqual(len(result["work"]),937)
        self.assertEqual(len(document["assignments"]),782)
        self.assertEqual(document["unique"],112218)
        self.assertEqual(result["work"][0]["samples"],518)


if __name__=="__main__":
    unittest.main()
