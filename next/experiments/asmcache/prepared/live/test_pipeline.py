# SPDX-License-Identifier: GPL-3.0-or-later
"""Simulate an early checkpoint, a complete join, and a late disagreement."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import live
import pipeline as pipe
from driver import Job


class Pipeline(TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.job = Job(self.root, self.root/"settings.cpp", self.root, [], 1)
        self.old = b"\t.type\tf, @function\nf:\n\tnop\n\t.size\tf, .-f\n"
        self.new = self.old.replace(b"nop", b"ret")
        self.rest = b"g:\n\tret\n"
        self.tail = b"\t.text\n"
        n = len(self.old)
        self.base = SimpleNamespace(assembly=self.old+self.rest+self.tail, index=[(0, n), (n, n+len(self.rest))])
        self.raw = f"1 0 {n} 0 {n}\ncheckpoint 2 {n} {n}\n".encode()
        self.source = self.root/"active.s"
        self.events = self.root/"events"
        self.state = self.root/"state"
        self.state.write_bytes(b"s")

    def test_omit_incomplete_events(self):
        done = Event()
        done.set()
        for data in (b"", b"continued 1 initial UID\n", self.raw[:-1], self.raw+b"bad\n"):
            self.events.write_bytes(data)
            with self.assertRaises(ValueError):
                pipe.checkpoint(self.events, done)

    def test_reject_wrong_prefix_and_edit(self):
        self.source.write_bytes(self.new)
        lines = pipe.r.lines(self.raw)
        self.assertEqual(pipe.prefix(self.base, self.source, lines, 1, {7:[1]})[0], self.new)
        for text, edits in ((self.old, {7:[1]}), (self.new[:-1], {7:[1]}),
                            (self.new, {7:[2]}), (self.new.replace(b"f,", b"x,"), {7:[1]})):
            self.source.write_bytes(text)
            with self.assertRaises(ValueError):
                pipe.prefix(self.base, self.source, lines, 1, edits)

    def run_join(self, late):
        seen = Event()
        ok = SimpleNamespace(returncode=0, stderr=b"", stdout=b"")

        def worker(_cmd, _cwd):
            self.source.write_bytes(self.new)
            self.events.write_bytes(self.raw)
            self.assertTrue(seen.wait(3), "assembler waited for GCC to exit")
            self.job.asm.write_bytes(late+self.tail+pipe.POISON)
            self.job.dep.write_bytes(b"deps")
            self.events.write_bytes(self.raw+b"done 2 1\n")
            return ok

        def assembler(cmd, cwd):
            self.assertEqual(cmd[2].read_bytes(), self.new+self.rest+self.tail)
            self.assertNotEqual(cmd[4], self.job.obj)
            cmd[4].write_bytes(b"private")
            seen.set()
            return ok

        parser = SimpleNamespace(job=SimpleNamespace(asm=self.source), worker=worker)
        with patch.object(pipe.r, "run", assembler):
            return pipe.replay(self.job, self.root/"delta.so", self.base, self.state, 1, parser, {7:[1]})

    def test_early_and_late_agree(self):
        product, joined, stats = self.run_join(self.new)
        self.assertEqual(product.obj, b"private")
        self.assertEqual(joined, self.new+self.rest+self.tail)
        self.assertTrue(stats["discarded"]["equal"])
        self.assertFalse(self.job.obj.exists())
        self.assertFalse(list(self.root.glob("tentative-*")))

    def test_different_final_join_disposes_tentative_object(self):
        with self.assertRaisesRegex(ValueError, "early and final joins differ"):
            self.run_join(self.new.replace(b"ret", b"hlt"))
        self.assertFalse(self.job.obj.exists())
        self.assertFalse(list(self.root.glob("tentative-*")))


class Complete(TestCase):
    """The final .s can look correct even though a retained body or gap drifted."""
    def exercise(self, defect=None):
        from boundary import FRAME, Product, digest
        from frozen import Frozen
        from snapshot import save
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            work = root/"work"
            work.mkdir(mode=0o700)
            job = Job(work, work/"settings.cpp", work, [], 1)
            plugin = work/"delta.so"
            plugin.write_bytes(b"fixture")
            profile = dict(plugin=live.r.sha_file(plugin))
            old = b"\t.type\tf, @function\nf:\n\tnop\n\t.size\tf, .-f\n"
            new = old.replace(b"nop", b"ret")
            second, third = b"g:\n\tnop\n", b"h:\n\tret\n"
            gap1, gap2, tail = b"\t.text\n", b"\t.align 8\n", b"\t.text\n"
            before = old+gap1+second+gap2+third+tail
            expected = new+gap1+second+gap2+third+tail
            source, edited = b"before\n", b"after\n"
            a = len(old)+len(gap1)
            b = a+len(second)+len(gap2)
            positions = [(0, len(old)), (a, a+len(second)), (b, b+len(third))]
            binary = b"".join(FRAME.pack(1, 1, 2, i, x, y, i, i+1, 1, 1, 0, 0)+b"x"
                              for i, (x, y) in enumerate(positions, 1))
            blobs = (binary, before, b"span 1 1 1\ndone 3 0\n")
            ctx = digest(b"cfg")
            control = Product(0, b"", b"old", b"dep", 1, {})
            seal = save(root, "A", ctx, source, None, blobs, control, before, control)
            plan = live.p.encode([3, 5, 9], {3}, {2})
            (root/"selector.bin").write_bytes(plan)
            prep = live.p.Prepared(profile, ([], ""), ctx, seal, 0, {3}, plan)
            frozen = Frozen.open(root, prep, source)
            path = work/"private.s"
            good = SimpleNamespace(returncode=0, stdout=b"", stderr=b"")

            def worker(_cmd, _cwd):
                body = third.replace(b"ret", b"nop") if defect == "body" else third
                middle = gap2.replace(b"8", b"4") if defect == "gap" else gap2
                path.write_bytes(new+gap1+middle+body+tail+pipe.POISON)
                job.asm.write_bytes(path.read_bytes())
                job.dep.write_bytes(b"dep")
                prefix = f"1 0 {len(old)} 0 {len(new)}\ncheckpoint 2 {a} {a}\n"
                (work/"events").write_bytes(prefix.encode()+b"done 3 1\n")
                start = a+len(gap2)
                marks = f"2 {a} {a}\n3 {start} {start+len(body)}\n"
                (work/"events.positions").write_bytes(marks.encode())
                return good

            def assembler(cmd, cwd):
                self.assertEqual(cmd[2].read_bytes(), expected)
                cmd[4].write_bytes(b"new")
                return good

            parser = SimpleNamespace(trial=job, job=SimpleNamespace(asm=path), state=root/"A/state.bin",
                                     pin=None, worker=worker, metrics={})
            oracle = Product(0, b"", b"new", b"dep", 11, {})
            with patch.object(live.r, "profile", return_value=profile), \
                 patch.object(live.r, "headers", return_value=prep.inputs), \
                 patch.object(live.r, "include_paths", return_value=[]), \
                 patch.object(live.r, "ordinary", return_value=(oracle, expected)), \
                 patch.object(live.r, "run", assembler):
                return live.one(parser, root, {}, plugin, prep, source, edited, dict(edits=1), True, False,
                                overlap=True, frozen=frozen)

    def test_complete_overlap_and_frozen(self):
        result = self.exercise()
        self.assertEqual((result["skipped"], result["retained"], result["gaps"]), (1, 1, 2))

    def test_hidden_differences_block_the_same_join(self):
        for defect in ("body", "gap"):
            with self.assertRaisesRegex(ValueError, "changed interval or retained function"):
                self.exercise(defect)
