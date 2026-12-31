# SPDX-License-Identifier: GPL-3.0-or-later
"""Recreate the preselected workload and check the published aggregate arithmetic."""
import gzip
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import unittest

import verify_holdout as v

ROOT = Path(__file__).resolve().parent


def selection():
    with gzip.open(ROOT.parent/"featurewide"/"mac.json.gz") as file:
        population = ["QT_FEATURE_"+k for k, value in json.load(file)["inventory"].items()
                      if value == ["qtcore-config.h", 1] and k not in ("permissions", "datestring")]
    if len(population) != 39:
        raise ValueError("unexpected population")
    return sorted(population, key=lambda k: sha256(("igcc-16.2-qt6-sample-1:"+k).encode()).digest())[:5]


class Published(unittest.TestCase):
    def test_selection(self):
        self.assertEqual(v.measurement()[:16], "8ca92d8e77e53c9f")
        rows = json.loads((ROOT/"sample.json").read_bytes())
        self.assertEqual([r["edit"] for r in rows],
                         ["touch","QT_FEATURE_permissions","QT_FEATURE_datestring"] + selection())
        cases = rows[3:]
        self.assertEqual([r["first"] for r in cases], ["gcc","batch","gcc","batch","gcc"])
        self.assertTrue(all(0 < r["lookup_ns"] < r["batch_ns"] and
                            0 <= r["hits"] <= 47 and r["gcc_ns"] > 0 for r in rows))
        self.assertEqual([r["hits"] for r in cases], [44,44,44,0,44])
        self.assertEqual([r["edit"] for r in cases if r["changed"]], ["QT_FEATURE_itemmodel"])
        self.assertTrue(rows[2]["changed"])
        times = [sum(r[key] for r in cases) for key in ("gcc_ns","batch_ns")]
        self.assertEqual(times, [47766964080,20807761559])
        self.assertEqual(round(times[0]/times[1], 2), 2.30)
        self.assertEqual(round(median(r["gcc_ns"]/r["batch_ns"] for r in cases), 2), 3.47)


if __name__ == "__main__":
    unittest.main()
