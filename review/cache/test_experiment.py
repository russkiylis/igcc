#!/usr/bin/env python3
"""Small local checks. No installed igcc, ccache or zlib required."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import experiment as e
import report


class Protocol(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="cache-check-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.env = e.private_env(self.root)

    def test_cache_isolation_and_pch(self):
        with tempfile.TemporaryDirectory(dir=self.root) as first, tempfile.TemporaryDirectory(dir=self.root) as second:
            a = e.fresh_cache(self.env, first)
            b = e.fresh_cache(self.env, second)
            for name in ("CCACHE_DIR", "CCACHE_TEMPDIR"):
                (Path(a[name])/"marker").touch()
                self.assertEqual(list(Path(b[name]).iterdir()), [])
                self.assertNotEqual(a[name], self.env[name])
        reuse = self.root/"index"
        for index in range(2):
            with tempfile.TemporaryDirectory(dir=self.root) as tmp:
                env = e.fresh_cache(self.env, tmp, reuse)
                self.assertEqual(e.inode_kib(env), index)
                self.assertEqual(list(Path(env["CCACHE_DIR"]).iterdir()), [])
                (Path(env["CCACHE_DIR"])/"object").touch()
                (reuse/"inode-cache-64.v2").write_bytes(b"test")
        e.check_inputs(self.root)
        (self.root/"hidden.h.gch").mkdir()
        with self.assertRaisesRegex(ValueError, "precompiled header"):
            e.check_inputs(self.root)
        commands = "cc -c -MD input.c\n"*3
        self.assertEqual(e.compile_count(commands), 3)
        for replacement, error in (("-MMD", "full dependencies"),
                                   ("-MD -include-pch foo", "precompiled header"),
                                   ("-MD -x c-header", "precompiled header")):
            with self.assertRaisesRegex(ValueError, error):
                e.compile_count(commands.replace("-MD", replacement))

    def test_driver(self):
        e.patch_driver(self.root, self.env)
        with (self.root/"src/igcc.c").open("a") as source:
            source.write(r'''
int observe_exec(const char *program, char *const argv[]) {
    puts(program);
    puts(getenv("CCACHE_NAMESPACE"));
    for (int i = 0; argv[i]; ++i) puts(argv[i]);
    exit(0);
}
''')
        e.call(self.root, self.env, "cc", "-std=c17", "-Dexecv=observe_exec",
               '-DCACHE_KEY="probe"', "src/igcc.c", "-o", "igcc")

        def run(mode, *options, **env):
            env = self.env | {"IGCC_CACHE": mode, "CCACHE_NAMESPACE": "user"} | env
            return e.call(self.root, env, "./igcc", "-c", *options, "input.c").splitlines()

        expected = (("auto", "-MD", "igcc-probe:user", "true"),
                    ("cpp", "-MD", "igcc-cpp-probe:user", "false"),
                    ("1", "-MMD", "igcc-probe:user", "false"))
        for mode, flag, namespace, depend in expected:
            self.assertEqual(run(mode, flag, "-g")[:4],
                             ["/usr/bin/ccache", namespace, "/usr/bin/ccache", "depend_mode="+depend])
            self.assertEqual(run(mode, flag, "-g")[-5:], ["-pipe", "-c", flag, "-g", "input.c"])
        for options in ((), ("-MMD",), ("-MD", "-MMD"), ("-MD", "-include", "pre.h"),
                        ("-MD", "-fopenmp"), ("-MD", "@args"), ("-MD", "-E")):
            self.assertEqual(run("cpp", *options)[:2], ["/usr/bin/gcc-14", "user"])
        for env in ("CCACHE_DISABLE", "IGCC_DISABLE", "CCACHE_PREFIX", "COMPILER_PATH"):
            self.assertEqual(run("cpp", "-MD", **{env: "1"})[:2], ["/usr/bin/gcc-14", "user"])
        self.assertEqual(run("0", "-MD")[:2], ["/usr/bin/gcc-14", "user"])

    def test_mini_build(self):
        # Exercise real dependency tracking and the generated probe with a tiny mock codec.
        src, out = self.root/"src", self.root/"out"
        src.mkdir()
        (src/"CMakeLists.txt").write_text("""cmake_minimum_required(VERSION 3.20)
project(fixture C)
add_library(zlibstatic STATIC zutil.c codec.c)
""")
        (src/"zlib.h").write_text("""#define ZLIB_VERSION "1.3.1"
#define Z_OK 0
typedef unsigned long uLongf;
const char *zlibVersion(void);
int compress2(unsigned char *, uLongf *, const unsigned char *, uLongf, int);
int uncompress(unsigned char *, uLongf *, const unsigned char *, uLongf);
""")
        (src/"zutil.h").write_text('#include "zlib.h"\n')
        (src/"zutil.c").write_text('#include "zutil.h"\nconst char *zlibVersion(void) { return ZLIB_VERSION; }\n')
        (src/"codec.c").write_text("""#include "zutil.h"
#include <string.h>
int uncompress(unsigned char *d, uLongf *l, const unsigned char *s, uLongf n) {
    if (*l < n) return 1;
    memcpy(d,s,n);
    *l=n;
    return 0;
}
int compress2(unsigned char *d, uLongf *l, const unsigned char *s, uLongf n, int level) {
    return uncompress(d,l,s,n);
}
""")
        edit = e.prepare(src)
        env = self.env | {"PATH": ":".join(str(Path(shutil.which(t)).parent) for t in ("cmake", "ninja"))
                          + ":"+self.env["PATH"]}
        e.call(self.root, env, "cmake", "-G", "Ninja", "-S", src, "-B", out, "-DCMAKE_C_COMPILER=/usr/bin/cc")
        commands = e.call(out, env, "ninja", "-t", "commands", "cacheprobe")
        self.assertEqual(e.compile_count(commands), 3)
        original = e.call

        def call(cwd, env, *cmd):
            if cmd[0] == "readelf":
                return "mold test"
            return original(cwd, env, *cmd)

        stats = dict.fromkeys((*e.COUNTERS, "cache_size_kibibyte"), 0)
        with patch.object(e, "call", call), patch.object(e, "stats", return_value=stats):
            rows = e.trial(out, env, edit, 9, "none", 1)
        e.validate({"none": rows})
        self.assertEqual([row["compilations"] for row in rows.values()], [3, 1, 1, 2, 3])
        self.assertEqual(rows["body"]["query"], "1.3.1-h0-b9")
        self.assertEqual(rows["conditional"]["query"], "1.3.1-h9-b0")
        self.assertEqual(rows["conditional"]["objects"], rows["warm"]["objects"])
        self.assertEqual(rows["undo"]["objects"], rows["cold"]["objects"])
        with self.assertRaisesRegex(ValueError, "cache accounting"):
            e.validate({"none": rows, "depend": rows})

    def test_rebuild_uses_ninja_record_not_file_metadata(self):
        obj = self.root/"CMakeFiles/cacheprobe.dir/cacheprobe.c.o"
        obj.parent.mkdir(parents=True)
        obj.write_bytes(b"same bytes")
        log = self.root/".ninja_log"
        header = "# ninja log v6\n"
        name = obj.relative_to(self.root).as_posix()
        old = f"0\t8\t100\t{name}\tabc\n"
        last = f"0\t8\t120\t{name}\tabc\n"
        log.write_text(header+old+last)
        before = e.stamps(self.root)
        obj.chmod(obj.stat().st_mode ^ 0o100)
        self.assertEqual(e.stamps(self.root), before)
        log.write_text(header+last)  # Ninja compacted the log.
        self.assertEqual(e.stamps(self.root), before)
        log.write_text(header+last+f"0\t8\t140\t{name}\tabc\n")
        self.assertNotEqual(e.stamps(self.root), before)  # rebuilt with identical bytes
        log.write_text(header)
        with self.assertRaisesRegex(ValueError, "missing or duplicate object"):
            e.stamps(self.root)
        log.write_text(header+last)
        obj.unlink()
        self.assertEqual(e.stamps(self.root), {})  # stale record after a clean

    def test_schedule(self):
        orders = list(e.schedule(e.MODES, 6))
        self.assertEqual(len(orders), 7)
        self.assertEqual(orders, list(e.schedule(e.MODES, 6)))
        for left, right in zip(orders[1::2], orders[2::2]):
            self.assertCountEqual(left, e.MODES)
            self.assertEqual(left, right[::-1])

    def test_report(self):
        # One expected cpp hit in a two-file fan-out. No timings in this fixture are data.
        data = dict(schema=1, modes=list(e.MODES), rounds=2, trials=[], planned_md=3, pch=False,
                    cache_scope="private-except-reuse")
        for index, order in enumerate(e.schedule(e.MODES, 2), 1):
            group = {}
            for mode in order:
                rows = {}
                for step, n in zip(e.STEPS, (3, 1, 1, 2, 3)):
                    h = index if step in ("conditional", "warm") else 0
                    b = index if step == "body" else 0
                    expected = f"1.3.1-h{h}-b{b}"
                    counts = [n, 0, 0]
                    if step in ("undo", "warm"):
                        counts = [0, n, 0]
                    if mode == "cpp" and step == "conditional":
                        counts = [1, 0, 1]
                    if mode == "none":
                        counts = [0, 0, 0]
                    rows[step] = dict(compilations=n, ms=1, cpu_ms=2, kib=0 if mode == "none" else 5,
                                      inode_before_kib=0, inode_kib=0 if mode in ("none", "noinode") else 10,
                                      query=expected, objects=e.digest(expected.encode()), dependencies="f"*64,
                                      counters=dict(zip(e.COUNTERS, counts)))
                group[mode] = rows
            data["trials"].append(group)
        output = io.StringIO()
        with redirect_stdout(output):
            report.summarize(data)
        self.assertIn("2 0 2", output.getvalue())  # excludes warm-up
        with self.assertRaisesRegex(ValueError, "wrong -MD"):
            report.check(data | {"planned_md": 4})
        with self.assertRaisesRegex(ValueError, "PCH configuration"):
            report.check(data | {"pch": True})
        invalid = deepcopy(data)
        invalid["trials"][1]["noinode"]["cold"]["inode_kib"] = 5
        with self.assertRaisesRegex(ValueError, "unexpected inode cache"):
            report.check(invalid)
        for field, value, error in (("dependencies", "0"*64, "different dependencies"),
                                    ("objects", "0"*64, "different objects"),
                                    ("cpu_ms", float("inf"), "invalid time"),
                                    ("counters", dict(zip(e.COUNTERS, [0, 0, 2])), "branch output")):
            invalid = deepcopy(data)
            invalid["trials"][2]["cpp"]["conditional"][field] = value
            with self.assertRaisesRegex(ValueError, error):
                report.check(invalid)


if __name__ == "__main__":
    unittest.main()
