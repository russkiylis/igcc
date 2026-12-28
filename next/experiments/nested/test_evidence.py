#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
import json
import unittest

from verify_nested import RESULTS, check_full, check_probe, raw


def load(key):
    return json.loads(raw(RESULTS, key))


class Outputs(unittest.TestCase):
    def test_header(self):
        data = load("probe")
        row = next(r for r in data["series"]["-O0"] if r["name"] == "includes_a")
        row["candidate"]["deps"] = "0"*64
        with self.assertRaisesRegex(ValueError, "different products"):
            check_probe(data)

    def test_recovery(self):
        data = load("probe")
        for k in ("candidate", "direct", "released"):
            data["series"]["-O2"][-1][k]["obj"] = "f"*64
        with self.assertRaisesRegex(ValueError, "stale state"):
            check_probe(data)

    def test_missing_work(self):
        for field in ("objects", "archives", "binary", "events", "help"):
            data = load("cmake")
            data["rounds"][0]["family"][field] = {}
            with self.subTest(field=field), self.assertRaises(ValueError):
                check_full(data, load("sdk"))

    def test_setup_time(self):
        data = load("cmake")
        side = data["rounds"][0]["family"]
        side["events"][0]["setup_ns"] = side["ns"]
        with self.assertRaisesRegex(ValueError, "overlap"):
            check_full(data, load("sdk"))


if __name__ == "__main__":
    unittest.main()
