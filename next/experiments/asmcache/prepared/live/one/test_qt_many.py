# SPDX-License-Identifier: GPL-3.0-or-later
"""Numeric transcript checks and a two-owner model with no machine instructions."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from struct import Struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import check_many as audit


class Indexed(unittest.TestCase):
    def test_pins_and_setup_charged_once(self):
        for name, pin in audit.PINS.items():
            self.assertEqual(sha256((audit.HERE/name).read_bytes()).hexdigest(), pin)
        doc = audit.published()
        result = audit.audit(doc)
        self.assertEqual(result["rounds"], 2)
        self.assertEqual(result["projected_cycle_ns"], result["first_ns"]+result["recording_ns"]
                         +sum(row["elapsed_ns"] for event in doc["events"][-2:] for row in event["rows"]))

    def test_reparse_and_reject(self):
        doc = audit.published()
        with TemporaryDirectory() as directory:
            path = Path(directory)/"trial.jsonl"
            raw = b"".join(map(audit.encode, doc["events"]))
            path.write_bytes(raw)
            self.assertEqual(audit.capture(path), doc)
            for invalid in (raw[:-1], b"{}\n"+raw, raw.replace(b'"stage":', b'"stage":1,"stage":', 1)):
                path.write_bytes(invalid)
                with self.assertRaises(ValueError):
                    audit.capture(path)

    def test_mutations(self):
        doc = audit.published()
        for index, field, value in ((0, "kind", 1), (2, "index_ns", 0), (2, "recording_ns", 1),
                                    (3, "checked", False), (4, "wall_ns", 1), (4, "rounds", 6),
                                    (5, "sites", 9), (5, "elapsed_ns", 1), (5, "relocation_fields", 2),
                                    (6, "functions", 1), (6, "control_first", 0),
                                    (6, "source", "private"), (6, "changed_offsets", 1),
                                    (6, "input_bytes", 1), (6, "assemble_ns", 0)):
            fresh = deepcopy(doc)
            events = fresh["events"]
            section = events[index] if index < 5 else events[index-2]["rows"][0]
            section[field] = value
            with self.subTest(index=index, field=field), self.assertRaises(ValueError):
                audit.audit(fresh)

    def test_two_owners(self):
        r = subprocess.run([sys.executable, "-B", "-Werror", __file__, "--models"],
                           capture_output=True, timeout=30)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, b"", b""))


def models():
    import qt_batch as batch
    import qt_many as many
    test = unittest.TestCase()
    rows = [f"site_{n}:\n".encode() for n in range(8)]
    old = b"".join(rows)
    fresh = b"".join(line+batch.INVERSION for line in rows)
    batch.verify_changes(old, fresh)
    for invalid in (fresh+batch.INVERSION, fresh.replace(batch.INVERSION, b"", 1), fresh+b"other:\n"):
        with test.assertRaises(ValueError):
            batch.verify_changes(old, invalid)

    def symbol(value, size):
        return SimpleNamespace(value=value, size=size)

    before, after = symbol(20, 10), symbol(40, 10)
    pair = SimpleNamespace(first=SimpleNamespace(fn=before),
                           saved=SimpleNamespace(entire=SimpleNamespace(fn=after)))
    plan = many.Plan(pair, (((16, 40),), ((24, 66),)), (((0, 10),), ((8, 10),)),
                     (((32, 35),), ((40, 60),)), (((48, 1),), ((56, 3),)),
                     (((64, 32),), ((72, 70),)))
    segment = (before, symbol(20, 34), 24, {1:3})
    tail = (after, symbol(64, 7), -2, {3:4})
    fields = Struct("<10Q")
    for shifts, expected in (([segment], (34, 10, 64, 90, 59, 84, 23, 67, 56, 94)),
                             ([segment, tail], (34, 7, 64, 88, 59, 82, 23, 68, 56, 92))):
        original = bytearray(fields.pack(10, 10, 40, 66, 35, 60, 21, 43, 32, 70))
        test.assertEqual(many.update(plan, shifts, original), 6)
        test.assertEqual(fields.unpack(original), expected)
    for unknown in ([], [tail], [segment, (after, symbol(64, 7), -2, {})],
                    [segment, (after, symbol(64, 7), -2, {3:7})]):
        with test.assertRaises(ValueError):
            many.update(plan, unknown, bytearray(fields.size))


if __name__ == "__main__":
    if sys.argv[1:] == ["--models"]:
        models()
    else:
        unittest.main()
