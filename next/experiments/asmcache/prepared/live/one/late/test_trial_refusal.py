# SPDX-License-Identifier: GPL-3.0-or-later
"""The local refusal receipt cannot turn a failed experiment into a usable result."""
from contextlib import nullcontext, redirect_stdout, redirect_stderr
from importlib.util import module_from_spec, spec_from_file_location
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import trial


class Fallback(TestCase):
    def test_smoke_runs_the_rebuilt_object_on_both_declines(self):
        # Other experiment directories on sys.path also contain smoke.py.
        spec = spec_from_file_location("late_smoke", Path(__file__).with_name("smoke.py"))
        smoke = module_from_spec(spec)
        spec.loader.exec_module(smoke)
        import batch

        for kind, expected in (("cross", 13), ("overload", 27)):
            with self.subTest(kind=kind), TemporaryDirectory() as tmp:
                work = Path(tmp)
                before, after = batch.pair(kind)
                parser, catalog = Mock(), Mock()
                parser.state = work/"state"
                parser.state.write_bytes(b"state")
                for name in ("sample.s", "events", "events.positions"):
                    (work/name).write_bytes(b"recorded")
                if kind == "overload":
                    catalog.select.return_value = [None]*batch.SAMPLE
                    (work/"result").touch()
                    parser.prepare.side_effect = ValueError("different call")
                else:
                    catalog.select.side_effect = ValueError("different owners")

                def compile_once(job):
                    version = job.source.read_bytes()
                    self.assertIn(version, (before, after))
                    obj = b"original" if version == before else b"replacement"
                    return SimpleNamespace(elapsed=1, obj=obj, deps=b"deps"), b"assembly"

                with (patch.object(smoke, "build", return_value=(None, 0, None, 0)),
                      patch.object(smoke, "Parser", return_value=nullcontext(parser)),
                      patch.object(smoke, "inspect", return_value=([1], {})),
                      patch.object(batch, "catalog", return_value=Mock(load=Mock(return_value=catalog))),
                      patch.object(smoke.c, "assemble", return_value=(SimpleNamespace(obj=b"original"), 0, 0)),
                      patch.object(smoke, "checked"), patch.object(smoke, "execute") as execute,
                      patch.object(smoke.r, "ordinary", side_effect=compile_once) as ordinary,
                      patch.object(smoke.r, "include_paths", return_value=()),
                      patch.object(smoke.r, "headers", return_value=((), None))):
                    self.assertEqual(smoke.case(work, work/"image", kind, False, False, bool_batch=True), 0)
                self.assertEqual(ordinary.call_count, 2)
                self.assertEqual([args.args[1:] for args in execute.call_args_list],
                                 [(b"original", 27), (b"replacement", expected)])

    def check_trial(self, ok):
        versions = {key:f"private-source-{key}".encode() for key in "ABC"}
        fixture = SimpleNamespace(OPTIONS=1, SOURCES={k:trial.digest(v) for k, v in versions.items()})
        with TemporaryDirectory() as tmp:
            root = Path(tmp)/"report"
            source = root/"work"/"ide"/"case.cpp"
            job = SimpleNamespace(source=source, flags=["-O0"], write=source.write_bytes)

            def unpack(work, archive):
                source.parent.mkdir(mode=0o700)
                source.write_bytes(versions["A"])

            def compile_once(current):
                self.assertIs(current, job)
                self.assertEqual(source.read_bytes(), versions["A"])
                if not ok:
                    raise ValueError("private-diagnostic")
                return SimpleNamespace(elapsed=1, obj=b"private-object", deps=b"deps"), b"private-assembly"

            harness = SimpleNamespace(INPUT="case.cpp", unpack=unpack,
                                      group=lambda *_:([job], {"options":1}),
                                      versions=lambda _:versions, reset=Mock(),
                                      include_paths=lambda *_:(), headers=lambda _:((),None),
                                      ordinary=Mock(side_effect=compile_once))
            output, errors = StringIO(), StringIO()
            with (patch.object(trial, "r", harness), patch.object(trial.p.s, "settings", fixture),
                  patch.object(trial, "build", side_effect=ValueError("private-diagnostic")),
                  redirect_stdout(output), redirect_stderr(errors)):
                args = (root/"archive", root/"image", root, 1, False, False)
                if ok:
                    self.assertIsNone(trial.run(*args))
                else:
                    with self.assertRaisesRegex(ValueError, "private-diagnostic"):
                        trial.run(*args)
            harness.reset.assert_called_once_with(job)
            harness.ordinary.assert_called_once_with(job)
            self.assertEqual(list(root.iterdir()), [root/"declined.json"])
            data = (root/"declined.json").read_bytes()
            record = json.loads(data)
            self.assertEqual(data, trial.c.canonical(record))
            self.assertEqual(record["fallback_ok"], int(ok))
            if ok:
                self.assertEqual(record["direct_ns"], 1)
                self.assertEqual(record["object_bytes"], len(b"private-object"))
                self.assertEqual(record["asm_bytes"], len(b"private-assembly"))
                self.assertGreaterEqual(record["fallback_check_ns"], 0)
            self.assertEqual(record["stage"], trial.Stage.BUILD)
            self.assertEqual(record["accepted"], 0)
            for text in (output.getvalue(), errors.getvalue(), data.decode(), trial.refusal.explain(record)):
                self.assertNotIn("private-", text)
                self.assertNotIn(tmp, text)

    def test_ordinary_fallback(self):
        self.check_trial(True)

    def test_failed_fallback(self):
        self.check_trial(False)
