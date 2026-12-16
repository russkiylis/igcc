"""Tests for the paired, eight-file screening run."""
from hashlib import sha256
from io import BytesIO
import tarfile
import tempfile
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import quick


class QuickCheck(TestCase):
    def setUp(self):
        self.manifest = {"cases": [{"id": "qml", "object": "qml.o", "object_sha256": "a"*64}]}
        self.result = {
            "cases_sha256": sha256(json.dumps(self.manifest, sort_keys=True).encode()).hexdigest(),
            "rounds": 2, "runs": [],
        }
        for i, side in enumerate(("base", "candidate", "candidate", "base", "base", "candidate")):
            ns = 10**9 * (50 if i < 2 else (2 if side == "base" else 1))
            sample = dict(id="qml", ns=ns, rss_kib=2000, object_sha256="a"*64, stderr_sha256="b"*64)
            self.result["runs"].append(dict(side=side, round=i//2, samples=[sample]))

    def test_first_reference_is_tied_to_the_actual_objects_and_compilers(self):
        manifest = json.loads(quick.LIST.read_text())
        report = json.loads((quick.BASE / "quick.json").read_text())
        self.assertEqual(quick.check_reference(manifest, report)["original_matches"], 8)
        with patch.dict(report["drivers"]["candidate"], cc1plus_sha256="b" * 64), self.assertRaises(ValueError):
            quick.check_reference(manifest, report)
        with patch.dict(manifest["cases"][0], object_sha256="b" * 64), self.assertRaises(ValueError):
            quick.check_reference(manifest, report)

    def test_exclude_warmups(self):
        summary = quick.summarize(self.manifest, self.result)
        self.assertEqual(summary["median_seconds"], [2, 1])
        self.assertEqual(summary["speedup"], 2)
        self.assertEqual(summary["matches"], 1)
        self.assertEqual(summary["original_matches"], 1)

    def test_distinguish_a_stable_difference_from_nondeterminism(self):
        for r in self.result["runs"]:
            if r["side"] == "candidate":
                r["samples"][0]["object_sha256"] = "c"*64
        self.assertEqual(quick.summarize(self.manifest, self.result)["matches"], 0)
        self.result["runs"][1]["samples"][0]["object_sha256"] = "a"*64
        with self.assertRaisesRegex(ValueError, "unstable"):
            quick.summarize(self.manifest, self.result)

    def test_reject_wrong_order_inputs_and_times(self):
        run = self.result["runs"][3]
        for update in (dict(side="candidate"), dict(round=2), dict(samples=[])):
            with patch.dict(run, update), self.assertRaises(ValueError):
                quick.summarize(self.manifest, self.result)
        for bad in (0, -1, float("nan"), True):
            with patch.dict(run["samples"][0], ns=bad), self.assertRaises(ValueError):
                quick.summarize(self.manifest, self.result)

    def test_check_plan_digest_before_reading_commands(self):
        self.manifest["database_sha256"] = "e"*64
        with patch.object(quick.check, "read", return_value=b"untrusted"), self.assertRaisesRegex(ValueError, "plan"):
            list(quick.compiler_rows(self.manifest, Path("dummy")))

    def unpack_entries(self, entries):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name) / "dest"
        pack = root.parent / "sample.tar.xz"
        with tarfile.open(pack, "w:xz") as archive:
            for name, content in entries:
                item = tarfile.TarInfo(name)
                if content is None:
                    item.type, item.linkname = tarfile.SYMTYPE, "../outside"
                    archive.addfile(item)
                else:
                    item.size = len(content)
                    archive.addfile(item, BytesIO(content))
        return root, quick.unpack(pack, root)

    def test_preserve_literal_runtime_paths_when_moving_header_search(self):
        base = quick.ORIGINAL
        define = f'-DQT_TESTCASE_BUILDDIR="{base}/real-gcc/qml"'
        actual = quick.rebase_flags([define, "-I" + base + "/src", "-Og"], Path("/slice"))
        self.assertEqual(actual, [define, "-I/slice/src", "-Og", f"-ffile-prefix-map=/slice={base}"])
        with self.assertRaisesRegex(ValueError, "unknown path option"):
            quick.rebase_flags(["-include" + base + "/src/header.h"], Path("/slice"))

    def test_only_rebase_generated_forwarders(self):
        header = f'#include "{quick.ORIGINAL}/src/demo.h"\n'.encode()
        root, count = self.unpack_entries([("real-gcc/forward.h", header), ("src/demo.h", header)])
        self.assertEqual(count, 1)
        self.assertEqual((root / "real-gcc/forward.h").read_text(), f'#include "{root}/src/demo.h"\n')
        self.assertEqual((root / "src/demo.h").read_bytes(), header)

    def test_slice_rejects_traversal_links_and_duplicates(self):
        for name, data in [("src/../../outside", b""), ("/src/escape", b""),
                           ("other/generated.h", b""), ("src/link", None)]:
            with self.assertRaises(ValueError):
                self.unpack_entries([(name, data)])
        with self.assertRaises(FileExistsError):
            self.unpack_entries([("src/a", b"x"), ("src/a", b"y")])

    def test_only_keep_source_dependencies_inside_the_slice(self):
        root = Path("/slice")
        for other in ("/outside/header", "../../other/foreign.h"):
            with patch.object(quick.subprocess, "check_output",
                              return_value=f"sample: {other} /slice/src/main.cpp\n".encode()), \
                    self.assertRaises(ValueError):
                quick.dependencies(root, [], "/slice/src/main.cpp")
