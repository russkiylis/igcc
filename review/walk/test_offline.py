#!/usr/bin/env python3
"""Validate recorded operation counts and the isolated x86_64 warning reference offline."""
from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
import io
import json
from pathlib import Path
import unittest

from fold_sites import classify
from report import summarize
from screen_vis import expected_warnings, PC_STDERR, decide, screen, verify
import verify_series
import verify_pair

DATA = Path(__file__).resolve().parent/"data"


def data(name):
    return json.loads((DATA/name).read_text())


def reports():
    return [data(f"ryzen040-{label}.json") for label in ("counts", "visibility", "signatures")]


def check(items):
    with redirect_stdout(io.StringIO()) as f:
        summarize(*items)
    return f.getvalue()


class Counts(unittest.TestCase):
    def test_counters(self):
        all_reports = reports()
        result = check(all_reports)
        self.assertEqual(result.count("mismatches=0"), 12)
        self.assertEqual(sum(row["counts"]["visibility"]["eligible"]
                             for row in all_reports[2]["units"]), 868282)

    def test_reject_inconsistent_reports(self):
        originals = reports()
        for experiment, section, key in [(0, "cpp", "duplicates"), (0, "sets", "elements"),
                                          (1, "abi", "mark_mode2"), (2, "visibility", "mismatches")]:
            with self.subTest(experiment=experiment, section=section, key=key):
                items = deepcopy(originals)
                items[experiment]["units"][0]["counts"][section][key] += 10_000_000
                with self.assertRaises(ValueError):
                    check(items)
        items = deepcopy(originals)
        items[2]["units"][0]["counts"]["visibility"]["mismatches"] = 1
        with self.assertRaisesRegex(ValueError, "disagrees"):
            check(items)
        items = deepcopy(originals)
        items[1]["units"][0]["source"] = "a"*64
        with self.assertRaisesRegex(ValueError, "mismatched"):
            check(items)

    def test_ellipsis_contexts(self):
        row = classify("l_paren ellipsis plus t r_paren x comma ellipsis r_paren "
                       "x plus ellipsis plus t r_paren t ampamp ellipsis r_paren "
                       "sizeof ellipsis l_paren args r_paren eof".split())
        self.assertEqual([row[f] for f in ("left", "right", "binary", "comma_ambiguous", "ellipsis")],
                         [1, 1, 1, 1, 5])

    def test_qt_reference(self):
        raw = expected_warnings()["qcustomplot", "syntax"]
        self.assertEqual(len(raw), 2833)
        self.assertEqual(sha256(raw).hexdigest(), PC_STDERR)
        self.assertEqual(raw.count(b"/work/vis042"), 8)
        self.assertEqual(raw.count(b"x86_64-linux-gnu"), 5)


class Performance(unittest.TestCase):
    def test_real_series(self):
        result = verify_series.main()
        self.assertTrue(result["screen"]["advance"])
        self.assertEqual(result["screen"]["metrics"]["wins"], 16)
        self.assertAlmostEqual(result["screen"]["metrics"]["wall"], 0.9832792113)
        self.assertAlmostEqual(result["screen"]["calibration"]["wall"], 1.0015949487)
        self.assertEqual(result["debug"]["wins"], 20)
        self.assertAlmostEqual(result["debug"]["wall_ms"], 0.9897869324)
        self.assertEqual(result["extra"], dict(pairs=4, module_pairs=2))

    def test_reject_mixed_or_missing_module_results(self):
        vis = data("vis.json")
        for key, message in (("driver", "compiler"), ("script", "script")):
            extra = data("extra.json")
            extra[key] = "0"*64
            with self.assertRaisesRegex(ValueError, message):
                verify_series.check_extra(extra, vis)
        extra = data("extra.json")
        before, after = (row["matched"] for row in extra["trials"][-2:])
        after["cmi"] = before["cmi"]
        with self.assertRaisesRegex(ValueError, "sensitivity"):
            verify_series.check_extra(extra, vis)
        del after["cmi"]
        with self.assertRaisesRegex(ValueError, "missing"):
            verify_series.check_extra(extra, vis)
        extra = data("extra.json")
        extra["trials"][0]["matched"]["rtti.stderr"] = "2"*64
        with self.assertRaisesRegex(ValueError, "unexpected"):
            verify_series.check_extra(extra, vis)

    def test_original_checker_stays_strict(self):
        vis, same = data("vis.json"), data("same.json")
        original = deepcopy((vis, same))
        expected = {(name, "syntax") for name in verify.PROJECTS}
        with self.assertRaisesRegex(ValueError, "qcustomplot diagnostics"):
            screen.screen(vis, expected, reference=same)
        self.assertTrue(decide(vis, same)["advance"])
        self.assertEqual((vis, same), original)
        self.assertIs(screen.check_measurements, verify.check_measurements)
        for label in ("vis", "same"):
            with self.subTest(label=label):
                vis, same = deepcopy(original)
                series = vis if label == "vis" else same
                qt = next(r for r in series["trials"] if r["name"] == "qcustomplot")
                qt["outputs"]["stderr"] = verify.EMPTY
                with self.assertRaisesRegex(ValueError, "qcustomplot diagnostics"):
                    decide(vis, same)
                self.assertIs(screen.check_measurements, verify.check_measurements)

    def test_reject_wrong_setup(self):
        vis, same = data("vis.json"), data("same.json")
        vis["trials"][0]["samples"][0]["order"].reverse()
        with self.assertRaisesRegex(ValueError, "order"):
            decide(vis, same)
        vis = data("vis.json")
        same["rounds"] = 2
        with self.assertRaisesRegex(ValueError, "4 x 4"):
            decide(vis, same)
        build = data("vis-build.json")
        build["patches"][0][1] = "1"*64
        with self.assertRaisesRegex(ValueError, "patch"):
            verify_series.check_build(data("vis-verified.json"), build, vis)
        for key, bad in (("unit.o", verify.EMPTY), ("unit.d", None), ("stderr", "0"*64)):
            with self.subTest(field=key):
                debug = data("debug.json")
                debug["units"][0]["outputs"][key] = bad if bad is not None else ""
                with self.assertRaises(ValueError):
                    verify_series.check_debug(debug, vis)


class IsolatedPair(unittest.TestCase):
    def setUp(self):
        self.identity = verify_pair.identity(data("vis.json")["driver_sha256"],
                                             *data("vis-build.json")["cc1plus"])

    def test_intel_series(self):
        verified = verify_pair.intel()
        syntax, debug = verified["speed"]["syntax"], verified["speed"]["debug"]
        self.assertEqual((syntax["wins"], debug["wins"]), (13, 12))
        self.assertAlmostEqual(syntax["wall_ms"], 0.9957512678)
        self.assertAlmostEqual(debug["wall_ms"], 0.9983489115)
        self.assertGreater(debug["projects"]["ninja"], 1)
        results = verified["differential"]
        self.assertEqual(sum(r["same_object"] for r in results.values()), 2503)
        self.assertEqual(sum(r["same_rejection"] for r in results.values()), 497)

    def test_arm64_post_bolt_format(self):
        # A real pair from a DIFFERENT experiment, testing only the validator.
        # Its timings say nothing about visibility2 on ARM.
        exp = DATA.parents[1]/"backtrace/data/exp1/arm64"
        base = DATA.parents[2]/"releases/0.4.0/arm64"
        def binary(path):
            digest, = [s.split()[0] for s in (path/"build-info").read_text().splitlines()
                       if s.endswith("  cc1plus")]
            return digest
        identity = verify_pair.identity(verify.read("syntax")["driver_sha256"],
                                        binary(base), binary(exp))
        series = verify_pair.evidence(exp/"speed.json")
        verified = verify_pair.check_speed(series, identity, "aarch64", 4)
        self.assertEqual([r["runs"] for r in verified.values()], [16, 16])
        with self.assertRaisesRegex(ValueError, "binaries"):
            verify_pair.check_speed(series, identity | {"frontends": self.identity["frontends"]},
                                    "aarch64", 4)
        series["units"][-1]["flags"] = [s.replace("aarch64-linux-gnu", "x86_64-linux-gnu")
                                        for s in series["units"][-1]["flags"]]
        with self.assertRaisesRegex(ValueError, "flags"):
            verify_pair.check_speed(series, identity, "aarch64", 4)

    def test_reject_contaminated_measurements(self):
        for key, value in [("heap_kib", 327680), ("params", ["-O2"])]:
            speed = data("intel/debug.json")
            speed["variants"]["control"][key] = value
            with self.assertRaisesRegex(ValueError, "GC settings"):
                verify_pair.check_speed(speed, self.identity, "x86_64", 4)
        speed = data("intel/debug.json")
        first = speed["units"][0]["samples"][0]
        speed["units"][0]["samples"][0] = dict(reversed(list(first.items())))
        with self.assertRaisesRegex(ValueError, "order"):
            verify_pair.check_speed(speed, self.identity, "x86_64", 4)
        speed = data("intel/debug.json")
        speed["units"].pop()
        with self.assertRaisesRegex(ValueError, "translation units"):
            verify_pair.check_speed(speed, self.identity, "x86_64", 4)

    def test_reject_different_sample(self):
        report = data("intel/differential.json")
        with self.assertRaisesRegex(ValueError, "console"):
            verify_pair.check_diff(report, "")
        report["cases_sha256"] = "0"*64
        with self.assertRaisesRegex(ValueError, "sample"):
            verify_pair.check_diff(report, (DATA/"intel/differential.txt").read_text())


if __name__ == "__main__":
    unittest.main()
