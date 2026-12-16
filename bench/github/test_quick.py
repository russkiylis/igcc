"""Tests for the paired, eight-file screening run."""
from hashlib import sha256
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import quick


class QuickCheck(TestCase):
    def setUp(self):
        self.manifest = {"cases": [{"id": "qml", "object": "qml.o", "object_sha256": "a"*64}]}
        self.result = {
            "cases_sha256": sha256(json.dumps(self.manifest, sort_keys=True).encode()).hexdigest(),
            "rounds": 2, "runs": [],
        }
        for i, side in enumerate(("base", "candidate", "candidate", "base", "base", "candidate")):
            ns = 10**9 * (50 if i < 2 else (2 if side == "base" else 1))
            sample = dict(id="qml", ns=ns, rss_kib=2000, object_sha256="a"*64, stderr_sha256="b"*64)
            self.result["runs"].append(dict(side=side, round=i//2, samples=[sample]))

    def test_exclude_warmups(self):
        summary = quick.summarize(self.manifest, self.result)
        self.assertEqual(summary["median_seconds"], [2, 1])
        self.assertEqual(summary["speedup"], 2)
        self.assertEqual(summary["matches"], 1)
        self.assertEqual(summary["original_matches"], 1)

    def test_distinguish_a_stable_difference_from_nondeterminism(self):
        for r in self.result["runs"]:
            if r["side"] == "candidate":
                r["samples"][0]["object_sha256"] = "c"*64
        self.assertEqual(quick.summarize(self.manifest, self.result)["matches"], 0)
        self.result["runs"][1]["samples"][0]["object_sha256"] = "a"*64
        with self.assertRaisesRegex(ValueError, "unstable"):
            quick.summarize(self.manifest, self.result)

    def test_reject_wrong_order_inputs_and_times(self):
        run = self.result["runs"][3]
        for update in (dict(side="candidate"), dict(round=2), dict(samples=[])):
            with patch.dict(run, update), self.assertRaises(ValueError):
                quick.summarize(self.manifest, self.result)
        for bad in (0, -1, float("nan"), True):
            with patch.dict(run["samples"][0], ns=bad), self.assertRaises(ValueError):
                quick.summarize(self.manifest, self.result)

    def test_check_plan_digest_before_reading_commands(self):
        self.manifest["database_sha256"] = "e"*64
        with patch.object(quick.check, "read", return_value=b"untrusted"), self.assertRaisesRegex(ValueError, "plan"):
            list(quick.compiler_rows(self.manifest, Path("dummy")))

    def test_only_keep_source_dependencies_inside_the_slice(self):
        root = Path("/slice")
        for other in ("/outside/header", "../../other/foreign.h"):
            with patch.object(quick.subprocess, "check_output",
                              return_value=f"sample: {other} /slice/src/main.cpp\n".encode()), \
                    self.assertRaises(ValueError):
                quick.dependencies(root, [], "/slice/src/main.cpp")
