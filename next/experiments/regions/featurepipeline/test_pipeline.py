# SPDX-License-Identifier: GPL-3.0-or-later
from contextlib import ExitStack
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from check_tools import build, digest, verified
import pipeline as p
import verify_pipeline as verify


class Images(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.binary = Path(tmp.name).resolve()/"images"
        build(cls.binary)
        cls.signature = digest(cls.binary.read_bytes())

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.files = []
        for i, raw in enumerate((b"a", b"b"*262144, bytes(range(256))*1300, b"\0"*999999)):
            path = self.root/str(i)
            path.write_bytes(raw)
            path.chmod(0o700)
            self.files.append((path, digest(raw)))

    def test_differential(self):
        for width in (1, 2):
            for i in (1, 2, 3, 4):
                verified(self.binary, self.signature, self.files[:i], width)
            for i in range(len(self.files)):
                tasks = self.files.copy()
                tasks[i] = tasks[i][0], digest(b"incorrect")
                with self.assertRaises(ValueError):
                    verified(self.binary, self.signature, tasks, width)

    def test_drift(self):
        path, pin = self.files[1]
        stat = path.stat()
        path.write_bytes(b"x"*stat.st_size)
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        with self.assertRaises(ValueError):
            verified(self.binary, self.signature, self.files, 2)
        with self.assertRaises(ValueError):
            verified(self.binary, digest(b"wrong"), self.files[:1], 2)
        a = self.root/"link"
        a.symlink_to(self.files[0][0])
        pipe = self.root/"pipe"
        os.mkfifo(pipe)
        plain = self.root/"plain"
        plain.write_text("a")
        plain.chmod(0o600)
        for f in (a, pipe, self.root, self.root/"missing", plain):
            with self.assertRaises(ValueError):
                verified(self.binary, self.signature, [(f, self.files[0][1])], 2)

    def test_invalid_protocol(self):
        path, pin = self.files[0]
        for args in ([], ["2"], ["0", pin, path], ["2", pin], ["2", pin, path.name],
                     ["2", pin.upper(), path], ["1", pin, path]*17):
            r = subprocess.run([self.binary, *args], capture_output=True, timeout=2)
            self.assertEqual((r.returncode, r.stdout, r.stderr), (2, b"", b""))


class Gate(unittest.TestCase):
    def setUp(self):
        self.test = SimpleNamespace(header=Path("qt.h"))
        self.args = SimpleNamespace(jobs=12, frozen=True, group_checker=Path("groups"))
        self.state = SimpleNamespace(sources=["unit"], test=self.test, check_images=lambda a:None,
                                     check_plan=lambda a, identity:(self.test, ["unit"]))
        st = self.enterContext(ExitStack())
        def mock(target, name, **kwargs):
            return st.enter_context(patch.object(target, name, **kwargs))
        mock(p.h, "Store", return_value=object())
        mock(p.p, "private_file")
        mock(p.ref, "dependency_state")
        mock(p, "read", return_value=(b"before", None))
        self.invoke = mock(p.ref, "invoke")
        self.choice = mock(p.mix, "choose", return_value=({"unit":("recheck", None)}, None))

    def test_all_workers_before_dispatch(self):
        started, ready = Event(), Event()
        def images(args):
            started.set()
            self.assertTrue(ready.wait(3))
        def plan(args, identity):
            self.assertTrue(started.wait(3))
            ready.set()
            return self.test, ["unit"]
        self.state.check_images = images
        self.state.check_plan = plan
        for jobs in (2, 12):
            started.clear()
            ready.clear()
            self.args.jobs = jobs
            *_, times = p.gate(self.args, self.state, "pin", "gen", "plan", b"header")
            self.assertTrue(all(0 < t <= times["gate_ns"] for t in times.values()))
        self.invoke.assert_not_called()

    def test_never_launch_on_failed_check(self):
        def fail(*args, **kw):
            raise ValueError("error")
        for lane in ("check_images", "check_plan", "inputs"):
            with self.subTest(lane):
                if lane == "inputs":
                    self.choice.side_effect = fail
                with patch.object(self.state, lane, fail, create=True):
                    with self.assertRaises(ValueError):
                        p.timed(self.args, self.state, "pin", "gen", "plan", b"h", Path("."), None)
                self.invoke.assert_not_called()

    def test_nested_timers(self):
        row = dict(total_ns=48, setup_ns=15, ninja_ns=33, edges=47, hits=46, compiled=1,
                   noop=True, lookup_ns=10, link_deps=1, outputs=digest(b"new"),
                   attempted=True, memory_bytes=123, receipt=digest(b"proof"))
        gcc = dict(stage="gcc", total_ns=120, setup_ns=2, ninja_ns=118, edges=47, hits=0,
                   compiled=47, rules={}, noop=True, lookup_ns=0, link_deps=1, outputs=digest(b"new"))
        overlap = dict(row, stage="overlap", plan_ns=7, image_ns=11, gate_ns=13)
        trial = dict(gcc=gcc, serial=dict(row, stage="serial"), overlap=overlap)
        seed = dict(identity=digest(b"before"), control=dict(outputs=digest(b"old"), link_deps=1))
        case = dict(name="filesystemwatcher-token", identity=digest(b"after"), hits=46, changed=1,
                    receipt=row["receipt"], consumer=verify.visits.consumer("filesystemwatcher-token"),
                    orders=[verify.order(0)], rows=[trial])
        verify.case(case, 1, seed)
        for key, value in (("image_ns", 14), ("lookup_ns", 14), ("gate_ns", 16), ("receipt", digest(b"z"))):
            with self.assertRaises(ValueError, msg=key):
                verify.case(dict(case, rows=[dict(trial, overlap=dict(overlap, **{key:value}))]), 1, seed)
