# SPDX-License-Identifier: GPL-3.0-or-later
from collections import Counter
from itertools import combinations
import json
from pathlib import Path
import unittest

from archive import digest,impact,read


class ArchivedPairs(unittest.TestCase):
    def test_pair_counts_from_the_independent_source_histogram(self):
        here = Path(__file__).resolve().parent
        projection = json.loads(read(here.parent/"impact.json")[0])
        impact.validate(projection)
        raw,data,names,candidates = impact.reference()
        # Each primary belongs to just one command in this particular
        # fixture. Independent enumeration needs no private file names.
        sources = projection["tables"]["source"]
        self.assertTrue(all(degree==1 for degree,_,_ in sources))
        changes = [lost for _,lost,count in sources for _ in range(count)]
        hits = candidates.bit_count()
        counts = Counter(str(hits-x-y) for x,y in combinations(changes,2))
        self.assertEqual(len(changes),len(names))
        expected = dict(parent=digest(raw),commands=len(names),hits=hits,pairs=dict(counts),
                        names=projection["paths"],masks=projection["distinct_masks"])
        self.assertEqual(json.loads(read(here/"mac.json")[0]),expected)


if __name__=="__main__":
    unittest.main()
