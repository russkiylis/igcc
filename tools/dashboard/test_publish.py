"""Reporting must use the verified direct compiler swap and preserve the last good result."""
import json
from hashlib import sha256
from pathlib import Path
import subprocess
import tempfile
import unittest

if __package__:
    from . import publish, server
else:
    import publish, server


class PublishTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name) / "display"
        self.raw = publish.ROOT / "bench/edit/data/qt-017.json"

    def test_legacy_report_is_scored_from_the_direct_pair(self):
        target = publish.publish(self.raw, "arm", "prev", data=self.data)
        raw = json.loads(self.raw.read_bytes())
        row, = server.state(self.data)["reports"]
        self.assertEqual(row["sha256"], sha256(self.raw.read_bytes()).hexdigest())
        self.assertEqual(row["ts"], 1797412658)
        self.assertEqual(row["jobs"], raw["jobs"])
        self.assertEqual(row["baseline"], "gcc")
        self.assertEqual(row["candidate"], "igcc")
        self.assertAlmostEqual(row["steps"]["clean"]["ratio"], .997, places=3)
        self.assertEqual(target.name, "arm-prev.json")
        self.assertEqual(target.stat().st_mode & 0o077, 0)

    def test_order_depends_on_measurement_time(self):
        self.data.mkdir()
        for slot, ts in [("arm-repeat", 2), ("arm-prev", 1), ("pc-current", 3)]:
            (self.data / (slot + ".json")).write_text(json.dumps(dict(kind="qt", ts=ts, jobs=6,
                 steps=dict(clean=dict(base_ms=30, igcc_ms=29, ratio=30/29)))))
        reports = server.state(self.data)["reports"]
        self.assertEqual([r["ts"] for r in reports], [3, 2, 1])
        self.assertEqual(reports[0]["machine"], "pc")

    def test_reject_bad_inputs_before_publish(self):
        for machine, slot in [("pc", "current"), ("x86", "prev"), ("../../", "current"), ("arm", "..")]:
            with self.subTest(machine=machine, slot=slot):
                self.assertRaises(ValueError, publish.publish, self.raw, machine, slot, data=self.data)
        self.assertFalse(self.data.exists())

    def test_corrupt_trials_do_not_replace_a_valid_file(self):
        target = publish.publish(self.raw, "arm", "prev", data=self.data)
        previous = target.read_bytes()
        broken = json.loads(self.raw.read_bytes())
        broken["trials"].pop()
        path = target.parent / "corrupt.json"
        path.write_text(json.dumps(broken))
        with self.assertRaises(subprocess.CalledProcessError):
            publish.publish(path, "arm", "prev", data=self.data)
        self.assertEqual(previous, target.read_bytes())


if __name__ == "__main__":
    unittest.main()
