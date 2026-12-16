#!/usr/bin/env python3
"""Check the evidence shipped with a release. No compiler or network needed."""
from collections import Counter
import json
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bench"))
import report  # noqa: E402

VERSION = (ROOT / "VERSION").read_text().strip()
DATA = ROOT / "docs/results" / VERSION
COUNTERS = {"expected passes": "PASS", "unexpected failures": "FAIL",
            "expected failures": "XFAIL", "unsupported tests": "UNSUPPORTED",
            "unexpected successes": "XPASS", "unresolved testcases": "UNRESOLVED"}


def load(name):
    return json.loads((DATA / (name + ".json")).read_text(encoding="utf-8"))


def summary(name):
    lines = (DATA / (name + ".sum")).read_text().splitlines()
    result = Counter()
    for line in lines:
        if line.startswith("# of "):
            kind, value = line[5:].rsplit(None, 1)
            result[COUNTERS[kind]] += int(value)
    if not result["PASS"]:
        raise ValueError(f"{name} missing pass count")
    return result


class Evidence(unittest.TestCase):
    def test_reports(self):
        paths = [DATA / (key + ".json") for key in report.SECTIONS]
        html = report.render(paths, research=DATA.parent)
        self.assertIn("igcc " + VERSION, html)
        self.assertNotIn("<script", html)
        self.assertEqual(html.count("<section "), len(paths) + len(report.EXPERIMENTS))
        self.assertEqual(re.findall(r'href="#(set\d+)"', html),
                         re.findall(r'<section id="(set\d+)"', html))
        self.assertNotIn("<!--", html)

    def test_single_build_and_balanced_schedule(self):
        installation = (DATA / "installed-package.log").read_text()
        for group in report.SECTIONS:
            series = load(group)
            info = series["versions"]["installed_igcc"]
            self.assertIn("\n".join(info), installation)
            for trial in series["trials"]:
                order = trial["order"]
                self.assertEqual(trial["rounds"], len(order))
                self.assertTrue(trial["warmup"])
                for i, keys in enumerate(order):
                    self.assertCountEqual(keys, trial["ms"].keys())
                    if i % 2:
                        self.assertEqual(keys, order[i-1][::-1])

    def test_projects(self):
        variants = {"projects": "RelWithDebInfo", "projects-release": "Release",
                    "projects-debug": "Debug"}
        for key, config in variants.items():
            trials = load(key)["trials"]
            self.assertCountEqual([t["name"] for t in trials],
                                  ["rebuild " + n for n in ("zlib", "fmtlib", "ninja-build")])
            for t in trials:
                self.assertEqual(t["config"], config)
                misses = int(t["hot_stats"]["cache_miss"])
                self.assertGreater(misses, 0)
                self.assertEqual(int(t["hot_stats"]["direct_cache_hit"]), misses*t["rounds"])

    def test_differential(self):
        for size in ("3000", "800"):
            reference = DATA.parent / "0.2.1"
            a = load("diff-" + size)
            for item in [a, *(json.loads((reference / (prefix + size + ".json")).read_text())
                               for prefix in ("diff-", "repack-"))]:
                self.assertEqual(item["differences"], [])
                self.assertEqual(sum(sum(v.values()) for v in item["results"].values()), int(size))
                for key in ("cases_sha256", "seed", "groups", "results"):
                    self.assertEqual(a[key], item[key])

    def test_clean_install(self):
        package = (DATA / "build.log").read_text()
        proof = (DATA / "minbase.log").read_text()
        installed = proof.split("Fresh minimal system, driver version " + VERSION)[1]
        digest = re.search(r"^([a-f0-9]{64})  igcc_.*\.deb$", package, re.M).group(1)
        self.assertIn(digest + "  /tmp/igcc.deb", installed)
        for check in ("gcc absent", "g++ absent", "gcc-14 present", "g++-14 present",
                      "PASS plain C and C++20", "PASS CMake", "PASS removal"):
            self.assertIn(check, installed)
        packaging = (DATA / "packaging.log").read_text()
        for name in ("main", "1", "2"):
            self.assertIn(digest + "  " + name + ".deb", packaging)

    def test_dejagnu_totals(self):
        # Read the 12 igcc summaries only, not the system compiler control.
        text = (ROOT / "docs/VALIDATION.md").read_text()
        paths = sorted(p.stem for p in DATA.glob("*.sum") if p.stem != "debian-modules")
        self.assertEqual(len(paths), 12)
        total = Counter()
        for stem in paths:
            data = summary(stem)
            total.update(data)
            if stem != "modules":
                self.assertEqual(data["FAIL"], 0, stem)
            link = f"](results/{VERSION}/{stem}.sum) |"
            row = next(line for line in text.splitlines() if link in line)
            self.assertEqual([int(x.replace(" ", "")) for x in row.split("|")[2:-1]],
                             [data[k] for k in ("PASS", "XFAIL", "UNSUPPORTED", "FAIL")])
        self.assertEqual(summary("modules"), summary("debian-modules"))
        self.assertEqual(total["UNRESOLVED"] + total["XPASS"], 0)
        overall = next(line for line in text.splitlines() if line.startswith("| **Всего**"))
        self.assertEqual([int(x.replace(" ", "")) for x in overall.split("|")[2:-1]],
                         [total[k] for k in ("PASS", "XFAIL", "UNSUPPORTED", "FAIL")])
        print("DejaGNU outcomes:", sum(total.values()), dict(total))

    def test_reject_inconsistent_samples(self):
        t = load("projects")["trials"][0]
        key = next(iter(t["ms"]))
        t["median_ms"][key] += 1
        with self.assertRaises(ValueError):
            report.trial(t)
        t = load("installed")["trials"][0]
        t["object_sha256"].popitem()
        with self.assertRaises(ValueError):
            report.trial(t)


if __name__ == "__main__":
    unittest.main(verbosity=2)
