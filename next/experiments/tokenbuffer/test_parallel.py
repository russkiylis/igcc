#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the child-only sampler and independently known batch statistics."""
from io import BytesIO
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import unittest

import parallel
from verify_parallel import verify


def fixture(reverse=False):
    names = [Path(name).name for name in parallel.QT.values()]
    rows = [{"base": [2_000_000_000, 200, 9000, 10], "step": [1_000_000_000, 180, 7976, 10]},
            {"step": [3_000_000_000, 200, 7976, 20], "base": [4_000_000_000, 250, 11048, 30]}]
    return dict(images={"base": "1" * 64, "step": "2" * 64}, jobs=12, reverse=reverse,
                interval_ns=10_000_000, inputs={n: "a" * 64 for n in names},
                products={n: ["b" * 64] * 3 for n in names}, rows=rows[::-1] if reverse else rows)


class Parallel(unittest.TestCase):
    def test_reader(self):
        value = b"VmRSS:\t8888 kB\nRssAnon:\t500 kB\nRssFile:\t8388 kB\n"
        with patch.object(Path, "open", autospec=True, return_value=BytesIO(value)) as read:
            self.assertEqual(parallel.anon_kib(42), 500)
            read.assert_called_once_with(Path("/proc/42/status"), "rb")
        with patch.object(Path, "open", return_value=BytesIO(b"State: Z\n")):
            self.assertEqual(parallel.anon_kib(43), 0)

    def test_collector(self):
        a = Mock(pid=11)
        b = Mock(pid=22)
        a.wait.return_value = b.wait.return_value = 0
        children = {a, b}
        selector = Mock()
        selector.__enter__ = Mock(return_value=selector)
        selector.__exit__ = Mock(return_value=False)
        selector.select.side_effect = [[(SimpleNamespace(fd=11, data=a), 1)],
                                       [(SimpleNamespace(fd=22, data=b), 1)]]
        selector.get_map.return_value = {}
        times = [10_000_000, 11_000_000, 20_000_000, 21_000_000, 22_000_000]
        with (patch.object(parallel.selectors, "DefaultSelector", return_value=selector),
              patch.object(parallel, "monotonic_ns", side_effect=times),
              patch.object(parallel, "anon_kib", side_effect=lambda pid: 100 * pid),
              patch.object(os, "pidfd_open", side_effect=lambda pid: pid, create=True),
              patch.object(os, "close") as close):
            self.assertEqual(parallel.collect(children, 0), (22_000_000, 3300, 2))
            self.assertFalse(children)
            self.assertEqual(close.call_count, 2)
        a.wait.assert_called_once()
        b.wait.assert_called_once()

    def test_summary(self):
        stats = verify(fixture(True), 12, 2, fixture())
        self.assertEqual(stats["paired"]["anon_peak_saved_mib"], 2)
        self.assertEqual(stats["paired"]["wall_ratio"], .625)
        self.assertEqual(stats["base"]["wall_median_s"], 3)
        self.assertAlmostEqual(stats["base"]["wall_sample_sd_s"], 2 ** .5)

    def test_invalid(self):
        for error in ("order", "jobs", "time", "interval", "samples", "identity", "products"):
            with self.subTest(error=error), self.assertRaises(ValueError):
                data = fixture(True)
                if error == "order":
                    data["rows"].reverse()
                elif error == "jobs":
                    data["jobs"] = 6
                elif error == "time":
                    data["rows"][0]["base"][0] = 0
                elif error == "interval":
                    data["interval_ns"] = 1
                elif error == "samples":
                    data["rows"][0]["step"][3] = 1
                elif error == "identity":
                    data["images"]["base"] = "d" * 64
                elif error == "products":
                    data["products"].clear()
                verify(data, 12, 2, fixture())


if __name__ == "__main__":
    unittest.main()
