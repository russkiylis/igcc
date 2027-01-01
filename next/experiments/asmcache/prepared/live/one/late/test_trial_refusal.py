# SPDX-License-Identifier: GPL-3.0-or-later
"""The local refusal receipt cannot turn a failed experiment into a usable result."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import trial


class Fallback(TestCase):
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
            self.assertEqual(record["stage"], trial.Stage.BUILD)
            self.assertEqual(record["accepted"], 0)
            for text in (output.getvalue(), errors.getvalue(), data.decode(), trial.refusal.explain(record)):
                self.assertNotIn("private-", text)
                self.assertNotIn(tmp, text)

    def test_ordinary_fallback(self):
        self.check_trial(True)

    def test_failed_fallback(self):
        self.check_trial(False)
