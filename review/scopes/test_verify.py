#!/usr/bin/env python3
"""The recorded scope experiment should fail verification after corruption."""
from contextlib import redirect_stdout
import io
import unittest
from unittest.mock import patch

import verify


class Evidence(unittest.TestCase):
    def setUp(self):
        self.binaries = verify.check_builds()

    def check_mutation(self, group, mutate, reason):
        read_one = verify.read

        def read(name):
            data = read_one(name)
            if name == group:
                mutate(data)
            return data

        with patch.object(verify, "read", read), redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(ValueError, reason):
                verify.verify()

    def test_keeps_controls(self):
        self.check_mutation("scale", lambda d: d["trials"].pop(), "coverage")
        self.check_mutation("objects", lambda d: d["trials"].pop(), "coverage")
        self.check_mutation("counts", lambda d: d["units"].pop(1), "unit inventory")

    def test_counter_contract(self):
        for field in ("namespace_hits", "after_namespace", "namespace_shadows"):
            with self.subTest(field=field):
                self.check_mutation("counts", lambda d: d["units"][2]["counts"].update({field: 1}),
                                    "unsafe scope")
        self.check_mutation("counts", lambda d: d["units"][-1]["counts"].update(namespace_names=1),
                            "counter range|n\\*m")

    def test_wrong_compiler(self):
        self.check_mutation("syntax", lambda d: d["frontends"].update(skip=self.binaries["control"]),
                            "wrong binaries")
        self.check_mutation("counts", lambda d: d.update(cc1plus=self.binaries["skip"]), "counter frontend")
        self.check_mutation("build-skip", lambda d: d.update(patches=[]), "patch provenance")

    def test_series(self):
        self.check_mutation("syntax", lambda d: d["trials"][2]["samples"][1]["order"].reverse(), "order")
        self.check_mutation("syntax", lambda d: d["trials"][2]["samples"].pop(), "missing samples")
        self.check_mutation("syntax", lambda d: d["trials"][0]["stats"]["wall_ms"].update(ratio=1),
                            "ratio")
        self.check_mutation("scale", lambda d: d["trials"][1]["samples"][0]["skip"].update(cpu_ms=0),
                            "invalid cpu")

    def test_arguments(self):
        self.check_mutation("syntax", lambda d: d["env"].update(IGCC_CACHE="1"), "compiler environment")
        self.check_mutation("objects", lambda d: d["trials"][0]["options"].pop(), "options")
        self.check_mutation("objects", lambda d: d["trials"][0]["flags"].append("-flto"), "input differs")

    def test_diagnostics(self):
        self.check_mutation("syntax", lambda d: d["trials"][-1]["outputs"].update(stderr=verify.EMPTY),
                            "diagnostics")
        self.check_mutation("objects", lambda d: d["trials"][1]["outputs"].update(object_sha256=None),
                            "invalid output")

    def test_clean(self):
        with redirect_stdout(io.StringIO()):
            verify.verify()


if __name__ == "__main__":
    unittest.main()
