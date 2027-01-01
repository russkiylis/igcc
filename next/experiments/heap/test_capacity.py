# SPDX-License-Identifier: GPL-3.0-or-later
from copy import deepcopy
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

import capacity
import check_headroom as h


class LiveMemory(unittest.TestCase):
    def test_overlap(self):
        traces = [[[1,20], [3,70], [6,0]], [[2,80], [3,30], [7,0]]]
        # The traces start with 20 + 80, then move to 70 + 30.
        self.assertEqual(capacity.peak(traces), [100,4])
        self.assertEqual(capacity.peak([traces[0], [[6,80],[7,50],[8,0]]]), [80,4])

    def test_missing_end_and_bad_clock(self):
        for trace in ([[1,1],[2,9],[3,1]], [[1,2],[1,3],[2,0]], [[1,0],[2,-1],[3,0]], []):
            with self.subTest(trace=trace), self.assertRaises(ValueError):
                capacity.peak([trace])

    @unittest.skipUnless(sys.platform == "linux", "requires procfs")
    def test_own_child(self):
        with TemporaryDirectory() as folder:
            out = Path(folder)/"rss.json"
            child = Path(folder)/"cc1plus"
            child.symlink_to(sys.executable)
            capacity.wrap(out, str(child), "-I", "-B", "-c",
                          "import time\nx = bytearray(8*1024*1024)\ntime.sleep(0.2)")
            peak, count = capacity.peak([json.loads(out.read_bytes())])
            self.assertGreater(peak, 4000)
            self.assertGreaterEqual(count, 2)


class Evidence(unittest.TestCase):
    def test_unbalanced_or_incomplete_data(self):
        data = json.loads((h.HERE/"headroom-1.json").read_bytes())
        self.assertTrue(h.check(data, h.DISCOVERY, False))
        for alter in (lambda d:d["results"].pop(),
                      lambda d:d["results"][0].update(policy="heap768"),
                      lambda d:d["results"][1].update(total_ns=1),
                      lambda d:d["results"][2]["rows"][0].__setitem__(2, True),
                      lambda d:d["names"].reverse(),
                      lambda d:d["results"][-1]["rows"].pop()):
            with self.assertRaises(ValueError):
                copy = deepcopy(data)
                alter(copy)
                h.check(copy, h.DISCOVERY, False)


if __name__ == "__main__":
    unittest.main()
