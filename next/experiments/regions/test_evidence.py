#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Adversarial checks on synthetic reports. No archived trial data is needed."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

if __package__:
    from . import verify_regions as v
else:
    import verify_regions as v


def digest(text):
    return sha256(text.encode()).hexdigest()


def fixture(direct=True, kind="assembly"):
    def step(index, output, decision, first, base, trial):
        return dict(decision=decision, first=first, base=base, ns=trial,
                    full=100 if decision == "miss" else 0, pre=0 if direct else 30,
                    deps=digest(f"{kind} dep {index}"), output=digest(f"{kind} {output}"))

    rows = []
    for version, amount in enumerate((311, 317, 421, 597, 311)):
        base = (1000, 2100, 1000, 1400, 3000)[version]
        trial = (1111, 900, 600, 1500, 2222)[version]
        decisions = (["miss"] * 4 if version == 0 else ["exact"] * 4 if version == 4 else
                     ["miss", "skipped", "skipped", "skipped"])
        rows.append([step(i, amount if i == 0 else i, decision, i % 2 == version % 2, base, trial)
                     for i, decision in enumerate(decisions)])
    edits = [step(0, "body3", "miss", False, 1900, 2000),
             step(0, "body5", "miss", True, 1600, 1000),
             step(0, "body3", "exact", False, 900, 1111)]
    images = {role: digest(kind + role) for role in ("base", "trace")}
    if kind == "object":
        images.update(base_cc1plus=digest("stock"), trace_cc1plus=digest("instrumented"))
    commands = {name: dict(base=digest(kind + name + "base"), trial=digest(kind + name + "trial"),
                           pre=None if direct else digest(kind + name + "pre")) for name in v.FILES}
    return dict(schema=2, kind=kind, direct=direct, entries=9, cache_bytes=4096, cwd=digest("build"),
                images=images, commands=commands, inputs={n: digest(n) for n in v.FILES},
                scripts={n: v.file_hash(v.HERE/n) for n in v.SCRIPTS}, rows=rows, edits=edits)


def steps(d):
    return [s for row in d["rows"] for s in row] + d["edits"]


class Evidence(unittest.TestCase):
    def test_four_modes_and_paired_medians(self):
        results = v.verify([fixture(d, k) for k in ("assembly", "object") for d in (True, False)])
        self.assertEqual(len(results), 4)
        for r in results:
            self.assertEqual(r["steps"], 23)
            self.assertEqual(r["header_new"], dict(samples=3, base_ns=5600, trial_ns=3600,
                                                    trial_over_base=0.6))
            self.assertEqual(r["header_initial"]["trial_ns"], 4444)
            self.assertEqual(r["header_return"]["trial_ns"], 8888)
            self.assertEqual(r["body_new"]["samples"], 2)
            self.assertEqual(r["body_new"]["trial_ns"], 1500)
            self.assertEqual(r["body_return"]["trial_ns"], 1111)

    def test_all_23_positions_are_checked(self):
        good = fixture()
        for index in range(23):
            for key in ("first", "decision", "full", "output", "deps"):
                bad = deepcopy(good)
                s = steps(bad)[index]
                if key == "first":
                    s[key] = not s[key]
                elif key == "decision":
                    s[key] = "miss" if s[key] != "miss" else "exact"
                elif key == "full":
                    s[key] = 0 if s[key] else 1
                else:
                    s[key] = digest("substituted product")
                with self.subTest(index=index, key=key), self.assertRaises(ValueError):
                    v.verify([good, bad])

    def test_structural_and_time_forgery(self):
        for key, replacement in (("kind", "linked"), ("schema", True), ("direct", 1),
                                 ("cache_bytes", -1), ("entries", 8), ("rows", []),
                                 ("cwd", "0" * 63), ("edits", [None, None])):
            bad = fixture()
            bad[key] = replacement
            with self.subTest(key=key), self.assertRaises(ValueError):
                v.validate(bad)
        for key, replacement in (("first", 1), ("base", True), ("base", 0), ("ns", 129),
                                 ("ns", 1.5), ("pre", 0), ("pre", -1), ("full", 0),
                                 ("output", "A" * 64), ("extra", "x")):
            bad = fixture(False)
            bad["rows"][0][0][key] = replacement
            with self.subTest(key=key, value=replacement), self.assertRaises(ValueError):
                v.validate(bad)

    def test_duplicate_or_missing_unit_or_reordered_steps(self):
        for operation in ("drop", "duplicate", "swap", "wrong edit"):
            bad = fixture()
            row = bad["rows"][2]
            if operation == "drop":
                row.pop()
            elif operation == "duplicate":
                row[3] = row[1]
            elif operation == "swap":
                bad["rows"][1], bad["rows"][2] = bad["rows"][2], bad["rows"][1]
            else:
                bad["edits"][2]["output"] = bad["edits"][1]["output"]
            with self.subTest(operation=operation), self.assertRaises(ValueError):
                v.validate(bad)

    def test_source_image_script_and_command_forgery(self):
        good = fixture()
        for section in ("scripts", "inputs", "images", "commands"):
            bad = fixture(False)
            if section == "commands":
                bad[section][v.FILES[1]]["trial"] = digest("other options")
            else:
                bad[section][next(iter(bad[section]))] = digest("another image")
            with self.subTest(section=section), self.assertRaises(ValueError):
                v.verify([good, bad])
        bad = fixture(kind="object")
        bad["images"]["base_cc1plus"] = bad["images"]["trace_cc1plus"]
        with self.assertRaises(ValueError):
            v.validate(bad)
        for direct in (False, True):
            bad = fixture(direct)
            bad["commands"][v.FILES[2]]["pre"] = digest("unexpected") if direct else None
            with self.assertRaises(ValueError):
                v.validate(bad)

    def test_across_platforms_sources_must_match_but_product_bytes_may_differ(self):
        mac, linux = fixture(), fixture(kind="object")
        linux["inputs"][v.FILES[2]] = digest("unrelated tree")
        with self.assertRaises(ValueError):
            v.verify([mac, linux])

    def test_consistently_substituted_product_needs_a_second_witness(self):
        good, other = fixture(), fixture(False)
        for row in other["rows"]:
            row[1]["output"] = digest("different debug section")
        v.validate(other)
        with self.assertRaises(ValueError):
            v.verify([good, other])
        other["cwd"] = digest("second build directory")
        v.verify([good, other])

    def test_independent_local_pins(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in v.FILES:
                path = root / name
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(name.encode())
            for kind in ("assembly", "object"):
                d = fixture(False, kind)
                commands = v.recipe(root/"base", root/"trial", root if kind == "assembly" else None)
                d["commands"] = deepcopy(commands)
                v.validate(d, source=root, images=d["images"], commands=commands)
                d["commands"][v.FILES[0]]["pre"] = digest("changed preprocessor")
                with self.assertRaises(ValueError):
                    v.validate(d, commands=commands)
                with self.assertRaises(ValueError):
                    v.validate(d, images={})
            (root/v.FILES[0]).write_bytes(b"modified")
            with self.assertRaises(ValueError):
                v.validate(fixture(), source=root)

    def test_report_pin_and_duplicate_json_keys(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.json"
            text = json.dumps(fixture())
            path.write_bytes(text.encode())
            v.verify([v.load(path, digest(text))])
            path.write_bytes((text + "\n").encode())
            with self.assertRaises(ValueError):
                v.load(path, digest(text))
            path.write_text('{"schema":2,' + text[1:], encoding="utf-8")
            with self.assertRaises(ValueError):
                v.load(path)


if __name__ == "__main__":
    unittest.main()
