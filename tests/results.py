#!/usr/bin/env python3
"""Check the evidence shipped with a release. No compiler or network needed."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import statistics
import sys
import unittest

from compare_runs import load_records

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bench"))
import report  # noqa: E402
import release_tables  # noqa: E402

VERSION = report.MEASURED_VERSION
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
    def test_offload_correction(self):
        fixed = DATA.parent / "0.2.3"
        package = (fixed / "packaging.log").read_text()
        minbase = (fixed / "minbase.log").read_text()
        sha = re.search(r"^([0-9a-f]{64})  /tmp/igcc.deb$", minbase, re.M)[1]
        self.assertEqual(package.count(sha + "  igcc_0.2.3_arm64.deb"), 2)
        self.assertIn(sha, (ROOT / "docs/VALIDATION.md").read_text())
        self.assertIn("PASS OpenMP device metadata for C and C++", minbase)
        self.assertIn("PASS removal, system toolchain retained", minbase)
        old = (DATA / "installed-package.log").read_text()
        for name in ("cc1", "cc1plus"):
            digest = re.search(r"^([0-9a-f]{64})  " + name + "$", old, re.M)[1]
            self.assertIn(f"{digest}  libexec/igcc/14/{name}\n", package)
        outcomes = Counter()
        for name in ("c", "cxx"):
            lines = (fixed / (name + "-gomp.log")).read_text().splitlines()
            self.assertEqual(lines[:2], lines[2:4])
            self.assertIn("Identical outcome records", lines[4])
            for field in lines[1].split():
                kind, count = field.split("=")
                outcomes[kind] += int(count)
        self.assertEqual(outcomes, {"PASS": 29008, "FAIL": 24, "UNSUPPORTED": 119, "XFAIL": 67})
        self.assertEqual(sum(outcomes.values()), 29218)
        self.assertIn("ig++ bytes 2543 offload table 0", (fixed / "offload-before.log").read_text())
        proof = (fixed / "offload-staged.log").read_text()
        self.assertEqual(proof.count("Identical .offload_var_table with .xword: g d b c f e"), 8)
        self.assertEqual(proof.count(".ifcvt identical "), 4)
        self.assertEqual(proof.count(".gimple identical "), 8)
        self.assertEqual(proof.count("Unseeded assembly differs"), 5)
        seeded = re.findall(r"^g(?:cc|\+\+) and i.* -frandom-seed=igcc .+\n.*\n.*\nAssembly identical ", proof, re.M)
        self.assertEqual(len(seeded), 6)

    def test_markdown(self):
        for path, tables in release_tables.TABLES.items():
            docs = (ROOT / "docs" / path).read_text().splitlines()
            for table in tables:
                for row in table():
                    self.assertEqual(docs.count(row), 1, f"Check {path}: {row}")

    def test_research_reference(self):
        # Candidate timings used the pre-strip files. Check the archive anchors.
        reference = (DATA / "reference.sha256").read_text().splitlines()
        anchors = {name: digest for digest, name in (s.split("  ", 1) for s in reference)}
        elapsed = []
        objects = 0
        for group in ("host-files", "host-projects"):
            series = json.loads((DATA.parent / (group + ".json")).read_text())
            for label, directory in (("Clang", "build/gcc"), ("Clang+BOLT", "bolt/final")):
                pair = series["candidate_sha256"][label]
                self.assertEqual(set(pair), {"cc1", "cc1plus"})
                for name, value in pair.items():
                    self.assertEqual(value, anchors[directory + "/" + name])
            for t in series["trials"]:
                report.trial(t)
                objects += len(t.get("object_hashes", {}))
                medians = t["median_ms"]
                elapsed.append(medians["Clang+BOLT"] / medians["Debian"])
        percent = 100 * (1 - statistics.geometric_mean(elapsed))
        self.assertEqual(len(elapsed), 8)
        self.assertIn(report.num(percent, 2) + "%", (ROOT / "docs/RESEARCH.md").read_text())
        self.assertEqual(objects, 67)

    def test_reports(self):
        paths = [DATA / (key + ".json") for key in report.SECTIONS]
        html = report.render(paths, research=DATA.parent)
        self.assertIn("igcc " + VERSION, html)
        for row in release_tables.sensitivity():
            if "Только GCC" in row or "Кеш пуст" in row:
                self.assertIn(">" + row.split("|")[2].strip() + "<", html)
        edit = next(t for t in load("iteration")["trials"] if t["name"] == "edit")
        times = edit["median_ms"]
        reduction = 100 * (1 - times["igcc"] / times["gcc-mold"])
        sign = "−" if reduction > 0 else "+"
        self.assertIn(">" + sign + report.num(abs(reduction), 2) + "%<", html)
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
                    "projects-debug": "Debug", "release-repeat": "Release"}
        for key, config in variants.items():
            trials = load(key)["trials"]
            self.assertCountEqual([t["name"] for t in trials],
                                  ["rebuild " + n for n in ("zlib", "fmtlib", "ninja-build")])
            for t in trials:
                self.assertEqual(t["config"], config)
                self.assertCountEqual(t["ms"],
                                      ["Debian", "igcc-compiler", "igcc-core", "igcc-empty", "igcc-warm"])
                misses = int(t["hot_stats"]["cache_miss"])
                self.assertGreater(misses, 0)
                self.assertEqual(int(t["hot_stats"]["direct_cache_hit"]), misses*t["rounds"])
                if key == "release-repeat":
                    self.assertEqual(t["rounds"], 12)
                    a, b = (t["control_traces"][k] for k in ("compiler", "core"))
                    self.assertEqual(a, b)
                    self.assertGreaterEqual(a["invocations"], misses)
                    self.assertEqual(sum(a["decisions"].values()), a["invocations"])
                    self.assertRegex(a["commands_sha256"], r"^[0-9a-f]{64}$")
                    for decision in a["decisions"]:
                        self.assertIn("cache=off pipe=gcc", decision)
                        self.assertNotIn("mold", decision)
                else:
                    self.assertEqual(t["rounds"], 5)

    def test_compile_and_link_evidence(self):
        for name, count, rounds, field in (("installed", 3, 9, "object_sha256"),
                                            ("eigen", 2, 7, "sha256"),
                                            ("qcustomplot", 1, 5, "sha256"),
                                            ("oneshot", 2, 7, "elf_sha256")):
            data = load(name)
            self.assertEqual(len(data["trials"]), count)
            for t in data["trials"]:
                self.assertEqual(t["rounds"], rounds)
                self.assertEqual(t["ms"].keys(), t[field].keys())
                hashes = {h for values in t[field].values() for h in values}
                self.assertEqual(len(hashes), 1)
                self.assertRegex(hashes.pop(), "^[0-9a-f]{64}$")
                if name in ("eigen", "qcustomplot"):
                    self.assertEqual(t["ms"].keys(), t["median_peak_kib"].keys())
                    self.assertGreater(min(t["median_peak_kib"].values()), 0)
        qt = load("qcustomplot")
        t, = qt["trials"]
        self.assertEqual(t["client"], "stock g++ and Qt offscreen")
        self.assertIn("-g", t["flags"])
        self.assertIn("-O2", t["flags"])
        self.assertEqual(t["lines"], 35496)
        diagnostics = qt["debug_diagnostics"]
        self.assertEqual(diagnostics["returncode"], 1)
        self.assertEqual(diagnostics["stdout_bytes"], 0)
        self.assertEqual(diagnostics["stderr_bytes"], 3386)
        self.assertEqual(Counter(diagnostics["errors"]), {
            "-Werror=deprecated-declarations": 4, "-Werror=implicit-fallthrough=": 1})
        validation = (ROOT / "docs/VALIDATION.md").read_text().split("## Пакет 0.2.2\n")[0]
        self.assertIn(diagnostics["stderr_sha256"], validation)

    def test_same_linker(self):
        row, = load("comparison-mold")["trials"]
        self.assertEqual(row["config"], "RelWithDebInfo")
        self.assertEqual(row["target"], "ninja")
        self.assertEqual(row["ninja_jobs"], 4)
        self.assertEqual(row["rounds"], 5)
        self.assertEqual(set(row["ms"]), {"GCC", "igcc-compiler", "igcc-empty", "igcc-warm",
                                           "gcc-mold", "igcc-compiler-mold"})
        self.assertEqual(row["mold_targets"].keys(), row["ms"].keys())
        self.assertEqual(row["cache_stats"].keys(), row["ms"].keys())
        for variant, outputs in row["mold_targets"].items():
            self.assertEqual(outputs, {"ninja": variant not in ("GCC", "igcc-compiler")})
            self.assertEqual(len(row["cache_stats"][variant]), row["rounds"])
            for counts in row["cache_stats"][variant]:
                self.assertEqual(counts["cache_miss"], 29 if variant == "igcc-empty" else 0)
                self.assertEqual(counts["direct_cache_hit"], 29 if variant == "igcc-warm" else 0)
                self.assertEqual(counts["preprocessed_cache_hit"], 0)
        row["mold_targets"]["gcc-mold"]["ninja"] = False
        with self.assertRaises(ValueError):
            report.trial(row)

    def test_lto(self):
        readers = {}
        files = (DATA / "lto-candidates.log").read_text()
        for workload in ("lto-ninja-build", "lto-zlib"):
            t, = load(workload)["trials"]
            trace = t["trace"]
            self.assertCountEqual(trace, ["Debian", "igcc", "mold", "Clang-host", "LTO-PGO",
                                          "LTO-PGO+BOLT"])
            for name, variant in trace.items():
                digest = variant["lto1_sha256"]
                self.assertRegex(digest, r"^[0-9a-f]{64}$")
                self.assertEqual(readers.setdefault(name, digest), digest)
                variant_name = "Debian" if name in ("igcc", "mold") else name
                self.assertRegex(files, rf"(?m)^{re.escape(variant_name)} \d+\noriginal file +{digest}$")
                self.assertEqual(variant["wpa"], 1)
                self.assertEqual(variant["exec"].count("lto1"), 1 + variant["ltrans"])
                self.assertIn("ld.mold" if name == "mold" else "ld", variant["exec"])
            self.assertEqual(readers["Debian"], readers["igcc"])
            self.assertEqual(readers["Debian"], readers["mold"])
            self.assertEqual(len(set(readers.values())), 4)
            self.assertIn("-flto=auto", t["command"])
            self.assertGreater(t["objects"], 10)
            t["hashes"]["igcc"] = ["0" * 64]
            with self.assertRaises(ValueError):
                report.trial(t)

    def test_iteration(self):
        run = load("iteration")
        data = {t["name"]: t for t in run["trials"]}
        self.assertEqual(set(data), {"empty", "edit", "warm", "header"})
        self.assertEqual(data["empty"]["rebuilt"], data["warm"]["rebuilt"])
        self.assertEqual(len(data["edit"]["rebuilt"]), 1)
        self.assertTrue(data["edit"]["rebuilt"][0].endswith("/build.cc.o"))
        self.assertGreater(len(data["header"]["rebuilt"]), 1)
        self.assertLess(set(data["header"]["rebuilt"]), set(data["warm"]["rebuilt"]))
        for kind, trial in data.items():
            self.assertEqual(set(trial["counters"]),
                             {"gcc", "gcc-mold", "gcc-tools", "igcc", "igcc-no-pipe"})
            for variant, counts in trial["counters"].items():
                self.assertEqual("mold" in run["elfs"][variant], variant != "gcc")
                cached = variant not in ("gcc", "gcc-mold")
                n = len(trial["rebuilt"]) if cached else 0
                self.assertEqual(counts["cache_miss"], 0 if kind == "warm" else n)
                self.assertEqual(counts["direct_cache_hit"], n if kind == "warm" else 0)
                self.assertEqual(counts["preprocessed_cache_hit"], 0)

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
        replay = (DATA / "profile-rebuild.log").read_text()
        self.assertIn("Different original and replay objects 0", replay)
        self.assertEqual(replay.count(f"{digest}  igcc_{VERSION}_arm64.deb"), 2)
        self.assertIn("Packages identical (cmp)", replay)
        for meta in ("Installed-Size: ", "Version: "):
            self.assertIn(next(s for s in package.splitlines() if s.startswith(meta)), replay)
        for filename in ("compiler.profdata", "bolt/cc1.fdata", "bolt/cc1plus.fdata",
                         "bolt/final/cc1", "bolt/final/cc1plus", "build/gcc/cc1", "build/gcc/cc1plus"):
            self.assertGreaterEqual(replay.count(filename + ": OK"), 2)

    def test_dejagnu_totals(self):
        # Read the 12 igcc summaries only, not the system compiler control.
        text = (ROOT / "docs/VALIDATION.md").read_text()
        paths = sorted(p.stem for p in DATA.glob("*.sum"))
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
        self.assertEqual(summary("modules"), summary("debian/modules"))
        self.assertEqual(total["UNRESOLVED"] + total["XPASS"], 0)
        overall = next(line for line in text.splitlines() if line.startswith("| **Всего**"))
        self.assertEqual([int(x.replace(" ", "")) for x in overall.split("|")[2:-1]],
                         [total[k] for k in ("PASS", "XFAIL", "UNSUPPORTED", "FAIL")])
        print("DejaGNU outcomes:", sum(total.values()), dict(total))

    def test_dejagnu_records(self):
        # Check individual results, including duplicate outcomes for the same flags.
        debian = load_records(DATA / "records/debian.tsv.gz")
        igcc = load_records(DATA / "records/igcc.tsv.gz")
        log = (DATA / "debian-comparison.log").read_text()
        self.assertEqual(len(igcc), 12)
        for group, entries in igcc.items():
            self.assertEqual(entries, debian[group], group)
            digest = hashlib.sha256(b"".join(line + b"\n" for line in sorted(entries.elements())))
            self.assertEqual(log.count(digest.hexdigest() + " " + group + "/"), 2)
            outcomes = Counter(line.partition(b":")[0].decode("ascii") for line in entries.elements())
            self.assertEqual(outcomes, summary(group))
            self.assertEqual(outcomes, summary("debian/" + group))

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
        t = load("release-repeat")["trials"][0]
        t["control_traces"]["core"]["commands_sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            report.trial(t)


if __name__ == "__main__":
    unittest.main(verbosity=2)
