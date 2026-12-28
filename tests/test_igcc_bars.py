# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the published first-build example and its local chart generator."""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "docs/results/first-build"
sys.path.insert(0, str(ROOT / "tools"))
import igcc_bars as bars


class BuildCharts(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((DATA / "share.json").read_text())

    def test_checked_in_examples(self):
        for lang in ("en", "ru"):
            svg = bars.pilot(self.data, lang == "ru")
            self.assertEqual(svg, (DATA / f"times-{lang}.svg").read_text())
            xml = ElementTree.fromstring(svg)
            self.assertEqual(len(xml.findall(".//{*}path")), 2)
            self.assertIsNotNone(xml.find("{*}desc"))

    def test_custom_comparison(self):
        groups = [("one", "", [2, 1])]
        xml = bars.chart("Title", "", groups, "", labels=["A&B", "<new>"], comparison="B < A")
        shown = "".join(ElementTree.fromstring(xml).itertext())
        for phrase in ("A&B", "<new>", "B < A  −50.0%"):
            self.assertIn(phrase, shown)
        for labels, prefix in [(["base"], "a"), (["base", ""], "x"), (["a", "b"], None)]:
            with self.assertRaises(ValueError):
                bars.chart("", "", groups, "", labels=labels, comparison=prefix)

    def test_ignore_idle_and_private_fields(self):
        self.data["private"] = "<script>irrelevant</script>"
        self.data["pairs"][-1]["igcc"]["wall_ms"] = 123456789
        self.assertEqual(bars.pilot(self.data), (DATA / "times-en.svg").read_text())

    def test_detect_modified_measurement_or_summary(self):
        for value in (0, True, float("nan"), float("inf"), -1, 99999):
            with patch.dict(self.data["pairs"][0]["gcc"], wall_ms=value), self.assertRaises(ValueError):
                bars.pilot(self.data)
        with patch.dict(self.data["summary"]["new"], pairs=2), self.assertRaises(ValueError):
            bars.pilot(self.data)

    def test_titles_are_escaped_and_each_group_starts_at_zero(self):
        svg = bars.chart("One < Two", "A & B", [("test", "demo", [1, 2, 4]), ("next", "", [6, 6])], "")
        root = ElementTree.fromstring(svg)
        fg = [float(r.get("width")) for r in root.findall(".//{*}rect") if r.get("fill") in dict(bars.PALETTE).values()]
        self.assertEqual(fg, [162, 324, 648, 648, 648])
        self.assertEqual(root.find("{*}title").text, "One < Two")

    def test_shared_scale_preserves_times_across_two_target_sets(self):
        groups = [("all", "", [2, 4]), ("selected", "", [1, 2])]
        root = ElementTree.fromstring(bars.chart("Build", "", groups, "", common_scale=True))
        colors = dict(bars.PALETTE).values()
        fg = [float(r.get("width")) for r in root.findall(".//{*}rect") if r.get("fill") in colors]
        self.assertEqual(fg, [324, 648, 162, 324])

    def test_time_delta_uses_gcc_even_with_a_slower_third_compiler(self):
        groups = [("all", "", [10, 8, 20]), ("target", "", [4, 5])]
        text = bars.chart("Build", "", groups, "", common_scale=True)
        desc = ElementTree.fromstring(text).find("{*}desc").text
        self.assertIn("igcc vs GCC  −20.0%", desc)
        self.assertIn("igcc vs GCC  +25.0%", desc)
        self.assertEqual(bars.difference([10, 8.25], True), "igcc к GCC  −17,5%")
        self.assertEqual(bars.difference([10, 9.9999]), "igcc vs GCC  0.0%")
        self.assertEqual(bars.difference([1, 1]), "igcc vs GCC  0.0%")

    def test_hour_format_uses_elapsed_seconds_without_spurious_milliseconds(self):
        self.assertEqual(bars.duration(6550), "1:49:10")
        self.assertEqual(bars.duration(4645), "1:17:25")
        self.assertEqual(bars.duration(3600.032, True), "1:00:00,032")
        self.assertEqual(bars.duration(3599.9998), "1:00:00")
        self.assertEqual(bars.duration(65.5), "1:05.500")

    def test_never_replace_unrelated_output(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "existing.svg"
            target.write_text("original")
            link = Path(folder) / "link.svg"
            link.symlink_to(target)
            for name in (target, link, DATA / "share.json"):
                result = subprocess.run([sys.executable, "-B", bars.__file__, DATA / "share.json", name],
                                        capture_output=True)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(target.read_text(), "original")

    def test_both_translations_have_the_same_shell_examples(self):
        guide = (ROOT / "docs/QUICKSTART.md").read_text()
        parts = guide.split("\n# По-русски\n")
        self.assertEqual(len(parts), 2)
        blocks = [re.findall(r"~~~sh\n(.*?)\n~~~", s, re.S) for s in parts]
        self.assertEqual([s.replace("--lang ru", "--lang en") for s in blocks[1]], blocks[0])
        self.assertGreaterEqual(len(blocks[0]), 12)
        for script in blocks[0]:
            subprocess.run(["bash", "-n"], input=script, text=True, check=True)

    def test_readme_and_guide_links(self):
        guide = ROOT / "docs/QUICKSTART.md"
        for path in (guide, ROOT / "README.md"):
            for url in re.findall(r"\]\(([^)]+)\)", path.read_text()):
                if "://" in url:
                    continue
                page, _, anchor = url.partition("#")
                dest = (path.parent / page).resolve() if page else path
                self.assertTrue(dest.exists(), url)
                if dest == guide and anchor:
                    headings = re.findall("^#+ (.+)$", guide.read_text(), re.M)
                    self.assertIn(anchor, [h.lower().replace(" ", "-") for h in headings])

    def test_preset_compilers_and_cache_policy(self):
        config = json.loads((ROOT / "examples/first-build/CMakePresets.json").read_text())
        rows = {c["name"]: c for c in config["configurePresets"]}
        base = rows["igcc-common"]
        self.assertEqual(base["environment"]["IGCC_CACHE"], "0")
        self.assertIs(base["cacheVariables"]["CMAKE_DISABLE_PRECOMPILE_HEADERS"], True)
        self.assertIs(base["cacheVariables"]["CMAKE_UNITY_BUILD"], False)
        self.assertEqual(rows["igcc-check"]["cacheVariables"]["CMAKE_CXX_COMPILER"], "/usr/bin/ig++")
        self.assertEqual(rows["igcc-dev"]["environment"]["IGCC_CACHE"], "auto")
        for kind in ("testPresets", "buildPresets"):
            self.assertEqual({p["configurePreset"] for p in config[kind]}, rows.keys() - {"igcc-common"})
