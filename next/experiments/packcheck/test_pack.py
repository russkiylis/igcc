#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
import gzip
import json
import unittest

from probe import classify
from verify import RESULTS,validate

class Cases(unittest.TestCase):
    def setUp(self):
        self.data=json.load(gzip.open(RESULTS/"arm.json.gz"))
        self.control=self.data["tools"]["apple"]["cases"]["-std=c++20"]

    def test_labels(self):
        self.assertEqual(classify(1,b"internal compiler error: in iterative_hash_template_arg"),"ice_hash")
        self.assertEqual(classify(1,b"internal compiler error: no matching function"),"tool_error")
        self.assertEqual(classify(1,b"error: static assertion failed"),"static_assert")
        self.assertEqual(classify(-6,b"error: no matching function"),"tool_error")

    def test_coverage(self):
        self.assertEqual(validate(self.data,"arm")["apple"]["counts"],{"correct":90})
        del self.control["original"]
        with self.assertRaises(ValueError):
            validate(self.data,"arm")

    def test_crash_on_invalid_is_not_a_rejection(self):
        self.control["reject_first"]["result"]="ice_hash"
        self.assertEqual(validate(self.data,"arm")["apple"]["counts"],{"correct":89,"ice":1})

    def test_environment(self):
        self.control["mixed"]["result"]="tool_error"
        with self.assertRaises(ValueError):
            validate(self.data,"arm")

    def test_expectations(self):
        self.control["reject_last"]["result"]="other_diagnostic"
        self.assertEqual(validate(self.data,"arm")["apple"]["counts"],{"correct":89,"other":1})

if __name__=="__main__":
    unittest.main()
