# SPDX-License-Identifier: GPL-3.0-or-later
from copy import deepcopy
import unittest

import measurements as m


class Results(unittest.TestCase):
    def test_package(self):
        m.package()

    def test_mixed(self):
        name, *args = m.SAMPLES[1]
        data = m.read(name)
        m.check(data, *args)
        for change in (lambda x: x.update(driver="a"*64),
                       lambda x: x.update(jobs=2),
                       lambda x: x["records"].pop(),
                       lambda x: x["records"].reverse(),
                       lambda x: x["records"][1].__setitem__(3, False),
                       lambda x: x["records"][-4].__setitem__(6, 0),
                       lambda x: x["changed"].update(body=0)):
            with self.assertRaises(ValueError):
                bad = deepcopy(data)
                change(bad)
                m.check(bad, *args)

    def test_published_tables(self):
        from statistics import median
        doc = (m.HERE/"results/README.md").read_text()
        # Match the four policy columns at millisecond resolution. Rows may
        # have different preceding labels and hit counts after the last time.
        for sample in m.SAMPLES[1:]:
            data = m.read(sample[0])
            m.check(data, *sample[1:])
            for edit in ["cold", *data["edits"]]:
                times = [median(r[2] for r in data["records"]
                                if r[:2] == [mode, edit]) for mode in m.v.policies(2)]
                line = " | ".join(f"{x/1e9:.3f}" for x in times)
                self.assertIn("| "+line+" |", doc, (sample[0], edit))

    def test_sdktool_validation(self):
        data = m.read("sdk")
        modes = m.check_sdk(data)
        doc = (m.HERE/"results/README.md").read_text()
        from statistics import median
        for edit in m.SDK:
            times = [median(r[2] for r in data["records"]
                            if r[:2] == [mode, edit]) for mode in modes]
            self.assertIn("| "+" | ".join(f"{t/1e9:.3f}" for t in times)+" |", doc)
        for alter in (lambda x:x["changed"].update(header=0),
                      lambda x:x["edges"].update(cold=22),
                      lambda x:x.update(format=True),
                      lambda x:x["records"].pop(5),
                      lambda x:x["records"][10].__setitem__(slice(3,None), [0,22,0])):
            with self.assertRaises(ValueError):
                bad = deepcopy(data)
                alter(bad)
                m.check_sdk(bad)

    def test_persistent_cache(self):
        data = m.read("series")
        totals = m.sequential(data)
        self.assertEqual(set(totals), set(m.v.policies(2)))
        self.assertEqual(sum(map(sum, totals.values())), sum(r[2] for r in data["records"]))
        for change in (lambda x: x.update(driver="c"*64),
                       lambda x: x.update(format=True),
                       lambda x: x["records"].pop(0),
                       lambda x: x["records"][3].__setitem__(2, 0),
                       lambda x: x["records"][17].__setitem__(slice(4,None), [0,47,0]),
                       lambda x: x["changed"].update({"datestring-token":3})):
            with self.assertRaises(ValueError):
                bad = deepcopy(data)
                change(bad)
                m.sequential(bad)
