# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline evidence checks and synthetic layout tests. No compiler or private input required."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import check_sections as audit


class Transcript(unittest.TestCase):
    def test_pins_and_totals(self):
        self.assertEqual(sha256(audit.RUNNER.read_bytes()).hexdigest(), audit.RUNNER_PIN)
        doc = audit.published()
        sums = audit.audit(doc)
        self.assertEqual(sums["rounds"], 2)
        self.assertEqual(sums["full_cycle_ns"], sums["first_ns"]+sums["full_ns"])
        self.assertEqual(sums["projected_cycle_ns"],
                         sums["first_ns"]+sums["recording_ns"]+sums["projected_ns"])

    def test_roundtrip_and_refusals(self):
        doc = audit.published()
        original = b"".join(map(audit.encode, doc["events"]))
        with TemporaryDirectory() as directory:
            path = Path(directory)/"probe.jsonl"
            path.write_bytes(original)
            self.assertEqual(audit.capture(path), doc)
            for bad in (original[:-1], b"junk\n"+original, original+b"{}\n",
                        original.replace(b'"declared":', b'"declared":1,"declared":', 1)):
                path.write_bytes(bad)
                with self.assertRaises(ValueError):
                    audit.capture(path)

    def test_unexpected_changes(self):
        original = audit.published()
        for index, field, new in ((0, "hole", 128), (1, "kind", True), (2, "checked", 0),
                                  (2, "table_bytes", -1), (3, "rounds", 1), (3, "wall_ns", 1),
                                  (3, "path", "private"), (4, "shifted", 1), (4, "layout_ns", 0),
                                  (4, "full_ns", 1.5), (4, "elapsed_ns", 1), (5, "row", 0),
                                  (5, "control_first", False), (5, "links", 1), (5, "resized", 0),
                                  (5, "emitted_bytes", 28144232), (5, "body_shrink", 33)):
            doc = deepcopy(original)
            events = doc["events"]
            target = events[index] if index < 4 else events[3]["rows"][index-4]
            target[field] = new
            with self.subTest(index=index, field=field), self.assertRaises(ValueError):
                audit.audit(doc)

    def test_slow_run_is_valid(self):
        doc = audit.published()
        for row in doc["events"][-1]["rows"]:
            row["full_ns"] = 1
        sums = audit.audit(doc)
        self.assertGreater(sums["projected_ns"], sums["full_ns"])

    def test_assembly_models(self):
        # The older assembly experiments have different local modules called
        # probe. Keep the exact same import order as the standalone runner.
        run = subprocess.run([sys.executable, "-B", "-Werror", __file__, "--models"],
                             capture_output=True, timeout=30)
        self.assertEqual((run.returncode, run.stdout, run.stderr), (0, b"", b""))


def model(q, width, specs, advance, cap):
    """Toy section records only. The byte sequence has no executable ELF identity."""
    elf = q.elf
    align = q.previous.aligned

    def part(kind, start, size, alignment):
        return elf.Section(0, kind, 0, 0, start, size, 0, 0, alignment, 0)

    data = bytearray(64)
    data.extend(b"x"*width)
    sections = [part(0, 0, 0, 0), part(1, 64, width, 1)]
    for i, (kind, size, alignment) in enumerate(specs, 1):
        where = align(len(data), min(cap, alignment) if cap else alignment)
        sections.append(part(kind, where, size, alignment))
        occupied = 0 if kind == elf.NOBITS else size
        if occupied or advance:
            data.extend(bytes(where-len(data)))
            data.extend(bytes([i])*occupied)
    index = align(len(data), 8)
    data.extend(bytes(index-len(data)))
    elf.HEADER.pack_into(data, 0, bytes(16), 0, 0, 0, 0, 0, index, 0, 64, 0, 0, 64, len(sections), 0)
    for part in sections:
        data.extend(elf.SECTION.pack(*part))
    return SimpleNamespace(fn=SimpleNamespace(section=1),
                           obj=SimpleNamespace(raw=bytes(data), sections=sections))


def models():
    import qt_sections as q
    test = unittest.TestCase()
    for cap in (0, 8):
        for advance in (False, True):
            for specs in (((8, 10, 32), (1, 15, 2), (8, 8, 16), (1, 64, 2), (4, 32, 8), (1, 11, 1)),
                          ((1, 0, 1), (8, 70, 16), (1, 14, 2), (4, 128, 8)),
                          ((1, 15, 8), (1, 64, 2), (4, 72, 8))):
                for width in range(31, 51):
                    old = model(q, width, specs, advance, cap)
                    order = q.layout_order(old, (advance, advance, cap))
                    saved = SimpleNamespace(entire=old, order=order)
                    for delta in (-8, -2, 2, 8, 24):
                        fresh = model(q, width+delta, specs, advance, cap)
                        actual, _ = q.layout(saved, bytearray(old.obj.raw), b"x"*(width+delta))
                        test.assertEqual(actual, fresh.obj.raw)
    fn = lambda size: SimpleNamespace(value=64, size=size)
    external = (b"outside", b"")
    earlier = (5, external, 2, -4)
    area = (b"", q.CODE)
    old = SimpleNamespace(fn=fn(40), links=[earlier, (70, external, 2, -4), (110, area, 2, 120)])
    new = SimpleNamespace(fn=fn(32), links=[earlier, (71, external, 2, -4), (102, area, 2, 112)])
    test.assertEqual(q.reference_moves(old, new, -8), {6:7})
    for i, bad in ((0, (6, external, 2, -4)), (1, (100, external, 2, -4)), (1, (71, external, 4, -4)),
                   (2, (110, area, 2, 112)), (2, (102, area, 2, 120)), (2, (102, external, 2, 112))):
        changed = deepcopy(new)
        changed.links[i] = bad
        with test.assertRaises(ValueError):
            q.reference_moves(old, changed, -8)
    for invalid in (b"", b"\t.file 1\n\t.loc 1 2 3\n", b"\t.file 1\n\t.pushsection .text\n"):
        with test.assertRaises(ValueError):
            q.shared_text(invalid)


if __name__ == "__main__":
    if sys.argv[1:] == ["--models"]:
        models()
    else:
        unittest.main()
