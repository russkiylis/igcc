import json
from unittest import TestCase
from unittest.mock import patch

import paths


class Replay(TestCase):
    def setUp(self):
        self.case = {
            "plan": "p", "original_dir": "trial-abcdefgh", "compiler_sha256": "d",
            "removed": True, "objects": {"a.o": ["a"*64, True], "b.o": ["b"*64, False]},
        }
        initial = (10, {"a.o": "a"*64, "b.o": "c"*64}, "trial-abcdefgh",
                   {"plan": {"normalized_sha256": "p"}})
        fake = patch.object(paths, "inputs", return_value=initial)
        fake.start()
        self.addCleanup(fake.stop)
        gcc = {"compiler": {"/usr/bin/g++": {"sha256": "d"}}}
        self.bundle = {"trials": {"gcc": {"result.json": json.dumps(gcc)}}}

    def test_make_compares_full_argument_lists_without_executing_saved_commands(self):
        line = '/usr/bin/gcc -DVERSION="1 2" -c -o a.o ../a.c'
        driver = "/usr/bin/gcc"
        expected = {"a.o": None}
        self.assertEqual(paths.compile_lines("note\n" + line, expected, driver),
                         {"a.o": ["-DVERSION=1 2", "-c", "-o", "a.o", "../a.c"]})
        for text in ("", line.replace("-c ", ""), line.replace("a.o", "b.o"), line + "\n" + line):
            with self.assertRaises(ValueError):
                paths.compile_lines(text, expected, driver)

    def test_complete_replay_can_still_have_differences(self):
        self.assertEqual(paths.verify(self.bundle, "x86", self.case),
                         dict(identical=10, replayed=2, identical_after_replay=1, embedded_root=1, remaining=1))

    def test_reject_wrong_compiler_missing_outputs_and_incomplete_cleanup(self):
        for key, bad in (("compiler_sha256", "new"), ("plan", "other"), ("removed", False),
                         ("original_dir", "trial-xyz"), ("objects", {"a.o": ["a"*64, True]})):
            with self.subTest(field=key), patch.dict(self.case, {key: bad}), self.assertRaises(ValueError):
                paths.verify(self.bundle, "x86", self.case)
