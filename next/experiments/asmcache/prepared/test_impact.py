# SPDX-License-Identifier: GPL-3.0-or-later
from types import SimpleNamespace
from unittest import TestCase

import impact
from test_prepare import specimen


def base(*frames):
    data, index = b"", []
    for frame in frames:
        at = len(data)
        data += frame
        index.append((at, len(data)))
    return SimpleNamespace(assembly=data, index=index)


class Labels(TestCase):
    def test_drop_only_hits_after_emission(self):
        sample = base(b".text\nf:\n", b"g:\n", b".type h, @function\n")
        rows = impact.s.trace.decode(specimen()[2])
        hit, mark, emit = (7, 11, 104, 42, 1, 1), (8, 1, 2, 42, 0, 0), (9, 1, 2, 42, 0, 0)
        for fast in (False, True):
            kept = impact.reduce(sample, [mark, emit, hit, *rows], 0, {2, 3}, fast_scan=fast)
            self.assertEqual(kept, (0, {3}, {2}, 1))
            for prefix in ([mark, hit, emit], [mark, emit, (*hit[:-1], 0)], [hit], [mark]):
                with self.assertRaises(ValueError):
                    impact.reduce(sample, [*prefix, *rows], 0, {2, 3}, fast_scan=fast)
            eh = base(b".text\nf:\n", b".LEHB0:\n.LEHE0:\n", b".type h, @function\n")
            with self.assertRaises(ValueError):
                impact.reduce(eh, [mark, emit, hit, *rows], 0, {2, 3}, fast_scan=fast)

    def test_counters_and_ownership(self):
        pair = b".LEHB0:\nfoo\n.LEHE0:\n"
        pair2 = pair.replace(b"0:", b"1:")
        sites, count, bad = impact.labels(base(b"X.LEHB0:\n.LEHE0: #\n", pair, pair2))
        self.assertEqual((dict(sites), count, bad), ({2:1, 3:1}, 4, 0))
        for frames in ((pair, pair), (pair2,), (b".LEHB0:\n",), (b".LEHB0:\n", b".LEHE0:\n"),
                       (pair.replace(b".LEHE", b".LEHB"),)):
            self.assertGreater(impact.labels(base(*frames))[2], 0)

    def test_count_reads_after_visible_tree_output(self):
        sample = base(b"f:\n", b".LEHB0:\n.LEHE0:\n", b"g:\n")
        rows = impact.s.trace.decode(specimen()[2])
        rows = [(8, 1, 2, 42, 0, 0), (7, 14, 100, 42, 1, 1), *rows]
        result = impact.classify(sample, rows, {1, 2, 3}, 0)
        for name in ("eh_only", "reads", "constants"):
            self.assertEqual(result[name]["count"], 1)
        self.assertEqual(result["unaccounted"], 0)
        rows.insert(0, (7, 14, 100, 42, 1, 1))
        result = impact.classify(sample, rows, {1, 2}, 0)
        self.assertEqual((result["constants"]["count"], result["reads"]["count"]), (2, 0))
        self.assertEqual(result["unaccounted"], 1)
