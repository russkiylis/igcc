#!/usr/bin/env python3
"""Offline checks of the public deltas and each independently replayable recording."""
from hashlib import sha256
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

import once_explain as explain
import once_locus as locus
import once_min as mini


DATA = Path(__file__).resolve().parent/"data"
HASHES = {
    "once-delta-amd64": "235f19b32244c365bac0f589136ef27aeb9e0559b013ba175b2582dd262be817",
    "once-delta-arm64": "3e16295725225925cd9534d526e7067c685a7cb8b77bc23011a7c725e160ab88",
    "once-min-arm64": "bdcf00f2d6af33260f3d7e4936422b336e85d07a778ecc6634eebe799b94b537",
    "once-min-amd64": "93b1deb28490693bb113c512d962238bba15537805a73a0a653f4402c6b7913b",
    "once-locus-arm64": "fe88c08369a541e20d5f265dcdc3efe852486b3e6b6964cd46d918fb55b5fd17",
    "once-locus-amd64": "48925c0d74108c108d8a02470ef89e92ccbc9992950450ff6ecc767f2c170feb",
    "once-directives-arm64": "7f1f57c9395c0d2d98065b762e3f1519391c5f7c43d3568f99cefa975734ffaf",
}


class Results(unittest.TestCase):
    def load(self, name):
        raw = (DATA/(name+".json")).read_bytes()
        self.assertEqual(sha256(raw).hexdigest(), HASHES[name])
        self.assertNotRegex(raw, rb"[/\\@]|(?:\d+\.){3}\d+")
        return json.loads(raw)

    def test_architectures_and_aliases(self):
        records = [self.load("once-delta-"+arch) for arch in ("amd64", "arm64")]
        x, a = records
        for field in ("initial", "qcustomplot"):
            self.assertEqual(x[field], a[field])
        self.assertEqual({k: v["symbols_sha256"] for k, v in x["bodies"].items()},
                         {k: v["symbols_sha256"] for k, v in a["bodies"].items()})
        for record, machine, step, total, moved in ((x, "x86_64", 1, 489, 19), (a, "aarch64", 4, 554, 28)):
            self.assertEqual(record["machine"], machine)
            self.assertEqual(record["relocations"], dict(total=total, offset=moved, target_size=8, overlap=1))
            self.assertEqual(record["allocated_data_byte_deltas"], {"gcc_except_table": 4, "eh_frame": 14})
            self.assertEqual(record["exec_bytes"][1]-record["exec_bytes"][0], 8*step)
            for series in record["inputs"].values():
                self.assertRegex(series["report_sha256"], r"^[0-9a-f]{64}$")
                hashes = series["objects"]
                self.assertEqual(hashes["cpp"], hashes["none"])
                self.assertNotEqual(hashes["once"], hashes["none"])
            self.assertEqual(set(record["bodies"]), set(explain.LABELS))
            for name, b in record["bodies"].items():
                count = 2 if name == "comma_insert" else 1
                self.assertEqual(b["aliases"], 2 if name == "comma_ctor" else 1)
                self.assertEqual(len(b["nop_offsets"]), count)
                self.assertEqual(b["jumps_to_nop"], 0 if name.startswith("visit_") else count)
                self.assertEqual(b["size"][1]-b["size"][0], count*step)
                self.assertEqual(b["instruction_count"][1]-b["instruction_count"][0], count)
            bodies = record["bodies"].values()
            self.assertEqual(sum(v["branches"] for v in bodies), 18)
            self.assertEqual(sum(len(v["branch_edits"]) for v in bodies), 3)

    def test_private_pairs_when_requested(self):
        # Opt in explicitly. The normal test only needs the committed JSON.
        if "ONCE_CHECKS" not in os.environ:
            self.skipTest("set ONCE_CHECKS to one private checks041 directory to replay both recordings")
        data = explain.summarize(Path(os.environ["ONCE_CHECKS"]))
        arch = {"x86_64": "amd64", "aarch64": "arm64"}[data["machine"]]
        self.assertEqual(data, self.load("once-delta-"+arch))

    def test_historical_stamp_reader_cannot_mask_other_changes(self):
        raw = (DATA.parent/"experiment.py").read_bytes()
        expected = json.loads((DATA/"inode-arm64.json").read_bytes())["experiment"]
        self.assertEqual(explain.historical_experiment_hash(raw), expected)
        with self.assertRaisesRegex(ValueError, "unknown historical experiment source"):
            explain.historical_experiment_hash(raw+b"\n")

    def test_previous_arm_recording_matches_without_debug(self):
        prior = json.loads((DATA/"once-arm64.json").read_bytes())
        latest = self.load("once-delta-arm64")
        self.assertEqual(latest["compiler"], prior["compiler"]["cc1plus"])
        channel = prior["units"]["channel00007.cpp.o"]["no-debug"]
        self.assertEqual(latest["inputs"]["g0"]["objects"], {k: r["object"] for k, r in channel.items()})

    def test_partial_directives_on_minimal_input(self):
        record = self.load("once-directives-arm64")
        self.assertEqual(record["locus_sha256"], HASHES["once-locus-arm64"])
        objects = record["objects"]
        self.assertEqual(objects["direct"], objects["partial"])
        self.assertNotEqual(objects["direct"], objects["via"])
        log = "".join(f"{objects[k]}  {k}.o\n" for k in ("direct", "via", "partial"))
        self.assertEqual(sha256(log.encode()).hexdigest(), record["report_sha256"])

    def test_inserted_nop_does_not_hide_a_modified_branch_or_body(self):
        left = {0: ("je", b"\x74\x05"), 2: ("call", b"\xe8\0\0\0\0"), 7: ("ret", b"\xc3")}
        right = {**left, 7: ("nop", b"\x90"), 8: ("ret", b"\xc3")}
        obj = SimpleNamespace(machine="x86_64", relocations={1: [(3, 4, ("__assert_fail",), -4)]})
        good = explain.explain_body(obj, 1, left, right, "check")
        self.assertEqual(good["jumps_to_nop"], 1)
        for edit in ({0: ("je", b"\x74\x04")}, {8: ("ret", b"\xcb")}, {7: ("nop", b"\xc3")}):
            with self.assertRaises(ValueError):
                explain.explain_body(obj, 1, left, right | edit, "check")
        self.assertEqual(explain.branch("aarch64", 20, "b", (0x17ffffff).to_bytes(4, "little"))[1], 16)
        self.assertEqual(explain.branch("aarch64", 12, "b.eq", (0x54000040).to_bytes(4, "little"))[1], 20)

    def test_small_probe(self):
        for key in sorted(k for k in HASHES if k.startswith("once-min-")):
            data = self.load(key)
            self.assertEqual(data["source"], sha256(mini.SOURCE.encode()).hexdigest())
            self.assertEqual(set(data["trials"]), set(mini.CASES))
            for case, modes in data["trials"].items():
                for mode, counts in modes.items():
                    expected = dict.fromkeys(mini.FUNCTIONS, 0)
                    if case != "opt1":
                        expected["literal_switch"] = 1
                        expected["macro_switch"] = int(mode == "via")
                    self.assertEqual(counts, expected)

    def test_minimal_probes_agree(self):
        for family in ("once-min", "once-locus"):
            x86, arm = (self.load(f"{family}-{arch}") for arch in ("amd64", "arm64"))
            self.assertEqual((x86.pop("machine"), arm.pop("machine")), ("x86_64", "aarch64"))
            self.assertEqual(x86["version"], "14.2.0")
            self.assertEqual(x86, arm)

    def test_location_probe(self):
        for key in sorted(k for k in HASHES if k.startswith("once-locus-")):
            data = self.load(key)
            self.assertEqual(data["source"], sha256(locus.SOURCE.encode()).hexdigest())
            for mode, record in data["trials"].items():
                sites = {"literal": [24, 33]}
                if mode == "via":
                    sites.update(with_message=[16, 33], with_true=[20, 33],
                                 explained=[32, 13], macro_switch=[37, 29])
                for name in locus.FUNCTIONS:
                    expected = [sites[name]] if name in sites else []
                    self.assertEqual(record["reginfo"][name]["nops"], [])
                    self.assertEqual(record["nops"][name], len(expected))
                    for phase in ("outof_cfglayout", "final"):
                        self.assertEqual(record[phase][name]["nops"], expected)
                        if expected:
                            self.assertIn(expected[0], record[phase][name]["sites"])

    def test_gnu_instruction_and_rtl_parsing(self):
        for nop in ("90", "d503201f"):
            listing = "\n".join(f"0000 <{name}>:\n  0:\t{nop}\t nop" for name in locus.FUNCTIONS)
            self.assertEqual(locus.listing(listing), dict.fromkeys(locus.FUNCTIONS, 1))
        for pattern in ("(const_int 0 [0])", "(unspec [(const_int 0 [0])] UNSPEC_NOP)"):
            dump = "".join(f';; Function {name} ({name})\n(insn 8 7 9 3 {pattern} "probe.cpp":8:4 -1\n (nil))\n'
                           for name in locus.FUNCTIONS)
            for row in locus.rtl(dump).values():
                self.assertEqual(row["nops"], [[8, 4]])


if __name__ == "__main__":
    unittest.main()
