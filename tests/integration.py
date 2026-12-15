#!/usr/bin/env python3
"""Exercise the installed compilers or a provisional launcher. No user cache."""
import os
from pathlib import Path
import shlex
import shutil
import subprocess as sp
import sys
import tempfile
import unittest

SUITE = Path(__file__).resolve().parent
INSTALLED = "--installed" in sys.argv
BINDIR = Path(os.getenv("IGCC_BINDIR", "/usr/bin")).absolute()
CC, CXX = str(BINDIR / "igcc"), str(BINDIR / "ig++")
C, CPP = "/usr/bin/gcc", "/usr/bin/g++"


class Contracts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="igcc test ")
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(
            ("IGCC_", "CCACHE_", "GCC_EXEC_PREFIX", "COMPILER_PATH", "CMAKE_"))}
        self.env.update(LC_ALL="C", CCACHE_DIR=str(self.work / "cache"),
                        CCACHE_CONFIGPATH="/dev/null", CC=CC, CXX=CXX)
        self.write("unit.c", "int main(void) { return 0; }\n")
        self.write("unit.cpp", 'int main() { return __cplusplus < 202002L; }\n')

    def write(self, name, data):
        path = self.work / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data)

    def cmd(self, *argv, data=None, ok=True, **env):
        p = sp.run(argv, cwd=self.work, env=self.env | env, input=data, capture_output=True,
                   text=True, timeout=180)
        if (p.returncode == 0) != ok:
            self.fail(f"{shlex.join(argv)} -> {p.returncode}\n{p.stdout[-3000:]}\n{p.stderr[-3000:]}")
        return p

    def stats(self):
        return {k: int(v) for k, v in (s.split() for s in
                self.cmd("ccache", "--print-stats").stdout.splitlines())}

    def test_identity_and_specs(self):
        for base, driver in ((C, CC), (CPP, CXX)):
            for query in ("-dumpversion", "-dumpfullversion", "-dumpmachine",
                          "-dumpspecs", "-print-sysroot", "-print-multiarch",
                          "-print-libgcc-file-name", "-print-file-name=libstdc++.so",
                          "-print-prog-name=as", "--version", "--help"):
                with self.subTest(driver=driver, query=query):
                    self.assertEqual(self.cmd(base, query).stdout, self.cmd(driver, query).stdout)
            self.assertIn("gcc version 14.", self.cmd(driver, "-v").stderr)

    def test_frontends(self):
        for base, driver, exe, src in ((C, CC, "cc1", "unit.c"),
                                       (CPP, CXX, "cc1plus", "unit.cpp")):
            arg = "-print-prog-name=" + exe
            original = self.cmd(base, arg).stdout
            actual = self.cmd(driver, arg).stdout.strip()
            if INSTALLED:
                self.assertEqual(actual, "/usr/libexec/igcc/14/" + exe)
                self.assertNotEqual(Path(actual).read_bytes(),
                                    Path(original.strip()).read_bytes())
            self.assertIn(actual, self.cmd(driver, "-###", "-c", src).stderr)
            self.assertEqual(self.cmd(driver, arg, IGCC_DISABLE="1").stdout, original)
            self.assertEqual(self.cmd(driver, arg, COMPILER_PATH="/usr/bin").stdout, original)
            self.assertEqual(self.cmd(driver, "-B/usr/bin", arg).stdout, original)
            self.assertEqual(self.cmd(driver, "-fplugin=none", arg).stdout, original)

    def test_macros_includes(self):
        for base, driver, lang, std, hdr in [(C, CC, "c", "gnu17", "stdint.h"),
                                               (CPP, CXX, "c++", "c++20", "vector")]:
            opts = ("-std=" + std, "-O2", "-fPIC", "-dM", "-E", "-x", lang, "-")
            data = "#include <" + hdr + ">\n"
            expected = self.cmd(base, *opts, data=data)
            self.assertEqual(self.cmd(driver, *opts, data=data).stdout, expected.stdout)
            def includes(cc):
                text = self.cmd(cc, "-v", *opts, data=data).stderr
                return text.split("#include <...> search starts here:")[1].split("End of search list.")[0]
            self.assertEqual(includes(driver), includes(base))

    def test_objects_match(self):
        self.write("fun.c", "#include <stdint.h>\nuint64_t f(uint64_t x){return x*17+5;}\n")
        self.write("fun.cpp", "#include <algorithm>\nvoid f(int* b, int* e){std::sort(b,e);}\n")
        for base, driver, src in ((C, CC, "fun.c"), (CPP, CXX, "fun.cpp")):
            for level in ("-O0", "-O2", "-O3"):
                with self.subTest(src=src, level=level):
                    flags = [level, "-g", "-fPIC", "-ffunction-sections",
                             "-frandom-seed=test", "-c", src, "-o", "x.o"]
                    self.cmd(base, *flags)
                    before = (self.work / "x.o").read_bytes()
                    self.cmd(driver, *flags, IGCC_CACHE="0")
                    self.assertEqual((self.work / "x.o").read_bytes() == before, True,
                                     "object differs from Debian GCC")

    def test_diagnostics_exit_and_stdin(self):
        for base, driver, lang in ((C, CC, "c"), (CPP, CXX, "c++")):
            args = ("-fdiagnostics-color=never", "-Werror", "-Wall", "-x", lang, "-fsyntax-only", "-")
            for code, ok in (("int f(void) { return 0; }\n", True), ("int f( ;\n", False)):
                p = self.cmd(base, *args, data=code, ok=ok)
                q = self.cmd(driver, *args, data=code, ok=ok)
                self.assertEqual((q.returncode, q.stdout, q.stderr),
                                 (p.returncode, p.stdout, p.stderr))
            for flags in [[], ["-MD"]]:
                argv = ("-fno-such-flag-igcc=1", *flags, "-c", "unit.c" if base == C else "unit.cpp")
                p = self.cmd(base, *argv, ok=False)
                q = self.cmd(driver, *argv, ok=False)
                self.assertIn("unrecognized", q.stderr)
                self.assertEqual((q.returncode, q.stdout, q.stderr),
                                 (p.returncode, p.stdout, p.stderr))

    def test_spaces_response_files_and_side_effects(self):
        self.write("x y.c", "#ifndef VALUE\n#error missing\n#endif\nint f(void) {return VALUE;}\n")
        self.write("nested", '-DVALUE=42 -c "x y.c" -o "x y.o"\n')
        self.write("args", "@nested -MD -MF 'x y.d'\n")
        p = self.cmd(CC, "@args", IGCC_TRACE="1")
        self.assertIn("frontend=system", p.stderr)
        for path in ("x y.o", "x y.d"):
            self.assertTrue((self.work / path).is_file())
        self.cmd(CC, "-MD", "-c", "unit.c", "-save-temps=obj", "-o", "saved.o")
        for ext in "iosd":
            self.assertTrue((self.work / ("saved." + ext)).is_file())
        self.cmd(CC, "-S", "-o", "test.s", "unit.c")
        self.assertIn("main", (self.work / "test.s").read_text())
        self.assertIn("unit.c", self.cmd(CC, "-MM", "unit.c").stdout)

    def test_cache_hits_dependencies_and_invalidation(self):
        self.write("header.h", "#define N 40\n")
        self.write("sys/sys.h", "#define M 2\n")
        self.write("source.c", '#include "header.h"\n#include <sys.h>\nint main(void){return N+M!=42;}\n')
        flags = ("-isystem", "sys", "-MD", "-MT", "res.o", "-MF", "res.d", "-c", "source.c", "-o", "res.o")
        self.cmd(CC, *flags)
        initial = (self.work / "res.o").read_bytes()
        for path in ("res.o", "res.d"):
            (self.work / path).unlink()
        self.cmd(CC, *flags)
        self.assertEqual(initial, (self.work / "res.o").read_bytes())
        self.assertIn("sys/sys.h", (self.work / "res.d").read_text())
        self.assertGreaterEqual(self.stats()["direct_cache_hit"], 1)
        self.cmd(CC, "res.o")
        self.cmd("./a.out")
        self.write("sys/sys.h", "#define M 19\n")
        self.cmd(CC, *flags)
        self.cmd(CC, "res.o")
        self.cmd("./a.out", ok=False)
        self.write("header.h", "#define N 23\n")
        self.cmd(CC, *flags)
        self.cmd(CC, "res.o")
        self.cmd("./a.out")
        self.assertEqual(self.stats()["cache_miss"], 3)
        self.cmd(CC, "-O1", *flags, IGCC_CACHE="0")
        self.assertEqual(self.stats()["cache_miss"], 3)

    def test_linker_precedence(self):
        self.cmd(CC, "-c", "unit.c")
        self.cmd(CC, "unit.o", IGCC_LD="mold")
        def comment():
            return self.cmd("readelf", "-p", ".comment", "a.out").stdout
        self.assertIn("mold", comment())
        self.cmd(CC, "unit.o", "-fuse-ld=bfd", IGCC_LD="mold")
        self.assertNotIn("mold", comment())
        self.cmd(CC, "unit.o", "-fuse-ld=mold", IGCC_LD="bfd")
        self.assertIn("mold", comment())
        self.cmd(CC, "unit.o", IGCC_DISABLE="1", IGCC_LD="mold")
        self.assertNotIn("mold", comment())
        self.write("layout.ld", "SECTIONS { .extra : { *(.igcc) } } INSERT AFTER .text;\n")
        self.cmd(CC, "unit.o", "-Wl,-T,layout.ld")
        self.cmd("./a.out")

    def test_cache_policy(self):
        for opts in (("-MMD",), ("-MD", "-MMD"), ("-MD", "-H"), ("-MD", "--coverage")):
            r = self.cmd(CC, "-c", "unit.c", *opts, IGCC_TRACE="1")
            self.assertIn("cache=off", r.stderr)
        self.assertTrue((self.work / "unit.gcno").is_file())
        for _ in range(2):
            self.cmd(CC, "-c", "unit.c", IGCC_CACHE="1")
        self.assertEqual(self.stats()["direct_cache_hit"], 1)
        self.cmd(CC, "-c", "unit.c", IGCC_CACHE="1", CCACHE_NAMESPACE="other-project")
        self.assertEqual(self.stats()["cache_miss"], 2)
        for _ in range(2):
            self.cmd(CC, "-c", "unit.c", "-MD", CCACHE_DISABLE="1")
        self.assertEqual(self.stats()["direct_cache_hit"], 1)

    def test_inaccessible_cache(self):
        for key in ("CCACHE_DIR", "CCACHE_CONFIGPATH", "XDG_CACHE_HOME", "XDG_CONFIG_HOME"):
            self.env.pop(key, None)
        blocked = str(self.work / "unit.c" / "cannot-create")
        for env in [{"HOME": "/proc/igcc-missing-home"},
                    {"CCACHE_DIR": blocked},
                    {"CCACHE_DIR": str(self.work / "good"), "CCACHE_TEMPDIR": blocked},
                    {"XDG_CACHE_HOME": blocked, "HOME": str(self.work)}]:
            with self.subTest(env=env):
                trace = self.cmd(CC, "-MD", "-g", "-c", "unit.c", IGCC_TRACE="1", **env)
                self.assertIn("cache=off", trace.stderr)
                for path in ("unit.o", "unit.d"):
                    self.assertTrue((self.work / path).stat().st_size)
                    (self.work / path).unlink()

    def test_pipeline(self):
        for flags, env, expected in [
            (["-g"], {}, "added"), (["-g0"], {}, "gcc"), (["-pipe"], {}, "gcc"),
            (["-g"], {"IGCC_PIPE": "0"}, "gcc"), ([], {"IGCC_PIPE": "1"}, "added"),
            (["-g", "-save-temps=obj"], {}, "gcc"), (["-g", "-Wa,-L"], {}, "gcc")]:
            trace = self.cmd(CC, "-c", *flags, "unit.c", IGCC_TRACE="1", **env).stderr
            self.assertIn("pipe=" + expected, trace)

    def test_auto_link(self):
        self.cmd(CC, "-c", "unit.c")
        self.write("empty.c", "/* no global symbols */\n")
        self.cmd(CC, "-c", "empty.c")
        self.write("large.c", "const unsigned char data[1048576] = { 1 };\n")
        self.cmd(CC, "-c", "large.c")
        def has_mold(*flags):
            self.cmd(CC, "unit.o", *flags)
            self.cmd("./a.out")
            return "mold" in self.cmd("readelf", "-p", ".comment", "a.out").stdout
        inputs = ["empty.o"] * 6 + ["large.o"]
        self.assertFalse(has_mold(*(["empty.o"] * 7)))
        self.assertTrue(has_mold(*inputs))
        self.assertTrue(has_mold(*inputs, "-Wl,--dependency-file=link.d"))
        self.assertIn("large.o", (self.work / "link.d").read_text())
        self.assertFalse(has_mold(*inputs, "-Wl,--dependency-file=link2.d,--as-needed"))
        self.assertFalse(has_mold(*inputs, "-Wl,--as-needed"))
        self.assertFalse(has_mold(*inputs, "-lm"))
        self.assertFalse(has_mold(*inputs, "-fuse-ld=bfd"))

    @unittest.skipUnless(INSTALLED, "requires tuned frontends")
    def test_gc_limits_and_user_choice(self):
        for cc, lang in [(CC, "c"), (CXX, "c++")]:
            def threshold(prefix=(), flags=()):
                output = self.cmd(*prefix, cc, "-Q", "-x", lang, "-c", "/dev/null",
                                  "-o", "/dev/null", "--help=params", *flags).stdout
                return int(next(row.split()[-1] for row in output.splitlines()
                                if "ggc-min-heapsize" in row))
            self.assertLessEqual(threshold(), 262144)
            self.assertEqual(threshold(flags=["--param=ggc-min-heapsize=49152"]), 49152)
            self.assertLessEqual(threshold(["prlimit", "--as=268435456", "--"]), 131072)

    def test_cross_toolchain_abi(self):
        self.write("api.hpp", "#include <string>\nstd::string echo(std::string);\n")
        self.write("lib.cpp", '#include "api.hpp"\nstd::string echo(std::string value) {'
                              ' if(value.empty()) throw 42; return value + "!"; }\n')
        self.write("use.cpp", '#include "api.hpp"\nint main() {'
                              ' if(echo("igcc")!="igcc!") return 1;'
                              ' try { echo(""); } catch(int x) { return x!=42; } return 1; }\n')
        for lib, app in ((CPP, CXX), (CXX, CPP)):
            for flags in ([], ["-flto"]):
                self.cmd(lib, "-std=c++20", "-O2", *flags, "-c", "lib.cpp")
                self.cmd(app, "-std=c++20", "-O2", *flags, "use.cpp", "lib.o", "-o", "mixed")
                self.cmd("./mixed")

    def test_assembly_and_openmp(self):
        self.cmd(CC, "-S", "unit.c", "-o", "unit.S")
        self.cmd(CC, "unit.S", "-o", "asm")
        self.cmd("./asm")
        self.write("parallel.c", "int main(void){int sum=0;\n"
                                 "#pragma omp parallel for reduction(+:sum)\n"
                                 "for(int i=0;i<10;++i) sum+=i; return sum!=45;}\n")
        self.cmd(CC, "-O2", "-fopenmp", "parallel.c", "-o", "parallel")
        self.cmd("./parallel", OMP_NUM_THREADS="2")

    def test_pch_and_sanitizers(self):
        self.write("common.hh", "#include <vector>\n")
        self.write("use.cpp", '#include "common.hh"\nint main(){std::vector<int> v{42};return v[0]!=42;}\n')
        self.cmd(CXX, "-x", "c++-header", "common.hh", "-o", "common.hh.gch")
        result = self.cmd(CXX, "-Werror=invalid-pch", "-H", "use.cpp")
        self.assertIn("! common.hh.gch", result.stderr)
        self.cmd("./a.out")
        self.cmd(CC, "-fsanitize=undefined,address", "unit.c", "-o", "checked")
        self.cmd("./checked")

    def test_cmake(self):
        for generator in ("Ninja", "Unix Makefiles"):
            with self.subTest(generator=generator):
                out = generator.split()[0]
                p = self.cmd("cmake", "-G", generator, "-S", str(SUITE / "cmake"), "-B", out)
                for lang in ("C", "CXX"):
                    self.assertIn(f"The {lang} compiler identification is GNU 14.", p.stdout)
                self.cmd("cmake", "--build", out, "-j", "4")
                self.cmd("ctest", "--test-dir", out, "--output-on-failure")

    @unittest.skipUnless(shutil.which("moc"), "Qt5 development files not installed")
    def test_qt(self):
        self.cmd("cmake", "-S", str(SUITE / "qt"), "-B", "qt", "-G", "Ninja")
        self.cmd("cmake", "--build", "qt", "-j", "4")
        self.cmd("ctest", "--test-dir", "qt", "--output-on-failure")

    @unittest.skipUnless(INSTALLED, "requires installed package")
    def test_path_shims(self):
        path = "/usr/lib/igcc/bin:/usr/bin:/bin"
        self.write("unit.cpp", '#include <iostream>\nint main(){std::cout << "ok";}\n')
        for cmd, source in (("gcc", "unit.c"), ("cc", "unit.c"), ("g++", "unit.cpp"), ("c++", "unit.cpp")):
            self.assertIn("igcc:", self.cmd(cmd, source, "-o", "shim", PATH=path, IGCC_TRACE="1").stderr)
            self.assertEqual(self.cmd("./shim").stdout, "ok" if cmd.endswith("++") else "")
            self.assertTrue(shutil.which(cmd, path=path).startswith("/usr/lib/igcc/"))


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]], verbosity=2)
