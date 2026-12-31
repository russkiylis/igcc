# SPDX-License-Identifier: GPL-3.0-or-later
import unittest

import profile_changes as timings


class GccTimers(unittest.TestCase):
    table = b"""
Time variable                                               wall          GGC
 phase parsing                      :   1.20 ( 60%)  152M ( 68%)
 |name lookup                       :   0.22 ( 11%)   31M ( 14%)
 phase opt and generate             :   0.43 ( 21%)   40M ( 18%)
 unused timer                       :   0.04 (  2%)   112 (  0%)
 TOTAL                              :   2.00         223M
"""

    def test_only_wall_milliseconds_for_known_timers(self):
        self.assertEqual(timings.report(self.table),
                         dict(total=2000, parse=1200, backend=430, lookup=220))

    def test_reject_diagnostics_missing_and_duplicate_totals(self):
        for bad in (b"warning\n" + self.table, self.table + b"warning\n",
                    self.table.replace(b"TOTAL", b"other"), self.table.replace(b"2.00", b"0.00"),
                    self.table.replace(b"2.00", b"0.20"), self.table + self.table.splitlines()[-1]):
            with self.assertRaises(ValueError):
                timings.report(bad)
