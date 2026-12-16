#!/usr/bin/env python3
"""Exercise the installed compilers or a provisional launcher. No user cache."""
from concurrent.futures import ThreadPoolExecutor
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
TUNED = INSTALLED or "IGCC_TEST_FRONTENDS" in os.environ
FRONTENDS = Path(os.getenv("IGCC_TEST_FRONTENDS", "/usr/libexec/igcc/14"))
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
            if TUNED:
                self.assertEqual(actual, str(FRONTENDS / exe))
                self.assertNotEqual(Path(actual).read_bytes(),
                                    Path(original.strip()).read_bytes())
            self.assertIn(actual, self.cmd(driver, "-###", "-c", src).stderr)
            self.assertEqual(self.cmd(driver, arg, IGCC_DISABLE="1").stdout, original)
            self.assertEqual(self.cmd(driver, arg, COMPILER_PATH="/usr/bin").stdout, original)
            self.assertEqual(self.cmd(driver, "-B/usr/bin", arg).stdout, original)
            self.assertEqual(self.cmd(driver, "-fplugin=none", arg).stdout, original)

    def test_driver_prefix_with_shadowed_path(self):
        # Lookup by bare argv[0] can point GCC at an unrelated installation
        # and break liblto_plugin.so lookup even without an explicit -flto.
        for name in ("gcc", "g++"):
            self.write("shadow/bin/" + name, "#!/bin/sh\nexit 95\n")
            (self.work / "shadow/bin" / name).chmod(0o755)
        path = str(self.work / "shadow/bin") + ":/usr/bin:/bin"
        for stock, tool, src in ((C, CC, "unit.c"), (CPP, CXX, "unit.cpp")):
            for query in ("-print-file-name=liblto_plugin.so", "-print-prog-name=collect2"):
                expected = self.cmd(stock, query).stdout
                self.assertTrue(Path(expected.strip()).is_file())
                for disabled in ("0", "1"):
                    result = self.cmd(tool, query, PATH=path, IGCC_DISABLE=disabled)
                    self.assertEqual(expected, result.stdout)
            flags = ["-std=c++20"] if tool == CXX else []
            for mode in ([], ["-flto=auto"]):
                self.cmd(tool, *flags, *mode, src, "-o", "linked", PATH=path)
                self.cmd("./linked")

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

    def test_parallel_cache_and_non_ascii_paths(self):
        # Like separate Ninja jobs with their own depfiles and one cache.
        names = [f"модуль {i}" for i in range(12)]
        self.write("общие файлы/параметры.h", "#define OFFSET 1\n")
        for i, name in enumerate(names):
            self.write(name + ".c", f'#include "параметры.h"\nint f{i}(void) {{return {i}+OFFSET;}}\n')
        prototypes = "".join(f"int f{i}(void);\n" for i in range(len(names)))
        total = "+".join(f"f{i}()" for i in range(len(names)))
        self.write("main.c", prototypes + "int main(void){return " + total + "!=EXPECTED;}\n")
        def build(name):
            self.cmd(CC, "-MD", "-MF", name+".d", "-MQ", name+".o", "-I", "общие файлы",
                     "-O2", "-g", "-c", name+".c", "-o", name+".o")
            self.assertIn("параметры.h".encode(), (self.work / (name+".d")).read_bytes())
            return tuple((self.work / (name+ext)).read_bytes() for ext in (".o", ".d"))
        def link_and_run(offset):
            expected = sum(range(len(names))) + offset * len(names)
            self.cmd(CC, f"-DEXPECTED={expected}", "main.c", *(n+".o" for n in names), "-o", "app")
            self.cmd("./app")
        with ThreadPoolExecutor(4) as pool:
            first = list(pool.map(build, names))
            link_and_run(1)
            for name in names:
                for ext in (".o", ".d"):
                    (self.work / (name+ext)).unlink()
            self.assertEqual(list(pool.map(build, names)), first)
            self.assertEqual(self.stats()["direct_cache_hit"], len(names))
            link_and_run(1)
            self.write("общие файлы/параметры.h", "#define OFFSET 7\n")
            self.assertNotEqual(list(pool.map(build, names)), first)
            link_and_run(7)

    def test_split_dwarf(self):
        self.write("api.cpp", "template<int N> int twice(){return 2*N;}\nint f(){return twice<21>();}\n")
        flags = ("-c", "-g", "-gsplit-dwarf", "-O2", "-MD", "-frecord-gcc-switches",
                 "-frandom-seed=fixed", "api.cpp", "-o", "api.o")
        def build(driver):
            self.cmd(driver, *flags)
            result = {}
            for name in ("api.o", "api.d", "api.dwo"):
                path = self.work / name
                result[name] = path.read_bytes()
                self.assertTrue(result[name])
                path.unlink()
            return result
        reference = build(CPP)
        self.assertEqual(reference, build(CXX))
        self.assertEqual(reference, build(CXX))

    def test_include_search_environment(self):
        for i in (1, 2):
            self.write(f"includes{i}/value.h", f"#define N {i}\n")
        self.write("env.c", "#include <value.h>\nint main(void){return N-1;}\n")
        for i in (1, 2, 1):
            self.cmd(CC, "-c", "-MD", "env.c", CPATH=str(self.work / f"includes{i}"))
            self.assertIn(f"includes{i}/value.h", (self.work / "env.d").read_text())
            self.cmd(CC, "env.o")
            self.cmd("./a.out", ok=i == 1)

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

    def test_one_step_debug(self):
        for compiler, flags, expected in [
            (CC, ["-g", "unit.c"], "added"),
            (CXX, ["-std=c++20", "-O0", "-g", "unit.cpp"], "added"),
            (CC, ["-O2", "unit.c"], "gcc"),
            (CC, ["-g", "unit.c", "-Wa,-L"], "gcc"),
            (CC, ["-g", "unit.c", "-save-temps=obj"], "gcc"),
            (CC, ["-g", "unit.c", "-flto"], "gcc"),
            (CC, ["-g", "unit.c", "-lm"], "gcc"),
            (CC, ["-g", "-x", "c", "unit.c"], "gcc")]:
            with self.subTest(flags=flags):
                trace = self.cmd(compiler, *flags, "-o", "app", IGCC_TRACE="1").stderr
                self.assertIn("pipe=" + expected, trace)
                self.cmd("./app")
        self.cmd(CC, "-c", "unit.c")
        trace = self.cmd(CC, "-g", "unit.o", "-o", "output.c", IGCC_TRACE="1").stderr
        self.assertIn("pipe=gcc", trace)
        for mode in ("-E", "-S", "-fsyntax-only"):
            trace = self.cmd(CC, "-g", mode, "unit.c", IGCC_TRACE="1").stderr
            self.assertIn("pipe=gcc", trace)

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

    @unittest.skipUnless(TUNED, "requires tuned frontends")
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

    def test_openmp_device_metadata(self):
        # A host-only parallel loop works even when the compiler silently
        # omits offload data. Check the actual table and the complete output.
        for stock, tool, name, exe in ((C, CC, "device.c", "cc1"),
                                       (CPP, CXX, "device.cpp", "cc1plus")):
            self.write(name, "int sample = 42;\n#pragma omp declare target to(sample)\n")
            flags = ["-fopenmp", "-frandom-seed=igcc", "-S", name, "-o", "device.s"]
            self.cmd(stock, *flags)
            path = self.work / "device.s"
            reference = path.read_bytes()
            self.assertIn(b".offload_var_table:", reference)
            path.unlink()
            trace = self.cmd(tool, *flags, IGCC_TRACE="1")
            self.assertEqual(path.read_bytes(), reference)
            self.assertIn("frontend=system cache=off pipe=gcc", trace.stderr)
            query = "-print-prog-name=" + exe
            for arg in ("-fopenmp", "-fopenmp-simd", "-fopenacc", "-foffload=disable"):
                self.assertEqual(self.cmd(tool, arg, query).stdout,
                                 self.cmd(stock, arg, query).stdout)
            flags = ["-O2", "-g", "-fopenmp", "-MD", "-frandom-seed=igcc",
                     "-c", name, "-o", "device.o"]
            self.cmd(stock, *flags)
            path = self.work / "device.o"
            reference = path.read_bytes()
            path.unlink()
            trace = self.cmd(tool, *flags, IGCC_TRACE="1", IGCC_CACHE="1", IGCC_PIPE="1")
            self.assertIn("frontend=system cache=off pipe=gcc", trace.stderr)
            self.assertEqual(path.read_bytes(), reference)

    def test_cpp_modules(self):
        self.write("api.cpp", "export module answer;\nexport int evaluate(int n) {return 2*n;}\n")
        self.write("import.cpp", "import answer;\nint main(){return evaluate(21) != 42;}\n")
        flags = ["-std=c++20", "-fmodules-ts"]
        result = self.cmd(CXX, *flags, "-MD", "-c", "api.cpp", IGCC_TRACE="1")
        self.assertIn("cache=off", result.stderr)
        self.assertTrue((self.work / "gcm.cache/answer.gcm").is_file())
        self.cmd(CXX, *flags, "import.cpp", "api.o", "-o", "import")
        self.cmd("./import")

    def test_cpp_module_mapper(self):
        # GCC interprets @ after the pipe relative to cc1plus, not via PATH.
        flags = ["-std=c++20", "-fmodules-ts", "-fmodule-mapper=|@g++-mapper-server"]
        self.write("mapper.cpp", "export module value;\nexport int answer(){return 42;}\n")
        self.write("client.cpp", "import value;\nint main(){return answer()!=42;}\n")
        if TUNED:
            server = self.cmd(CPP, "-print-prog-name=g++-mapper-server").stdout.strip()
            self.assertTrue((FRONTENDS / "g++-mapper-server").samefile(server))
        self.cmd(CXX, *flags, "-c", "mapper.cpp")
        self.assertTrue((self.work / "gcm.cache/value.gcm").is_file())
        self.cmd(CXX, *flags, "client.cpp", "mapper.o", "-o", "importer")
        self.cmd("./importer")

    def test_cmake_module_dependencies(self):
        self.write("CMakeLists.txt", """cmake_minimum_required(VERSION 3.28)
project(module_probe LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
add_library(port STATIC)
target_sources(port PUBLIC FILE_SET CXX_MODULES FILES api.cppm)
add_executable(probe main.cpp)
target_link_libraries(probe PRIVATE port)
""")
        self.write("main.cpp", "import api;\n#include <cstdio>\n"
                               "int main(){std::printf(\"%d\", answer);}\n")
        def interface(n):
            self.write("api.cppm", f"export module api;\nexport constexpr int answer = {n};\n")
        interface(42)
        config = self.cmd("cmake", "-G", "Ninja", "-S", ".", "-B", "out",
                          "-DCMAKE_BUILD_TYPE=Debug")
        self.assertIn("CXX compiler identification is GNU 14.", config.stdout)
        for value in (42, 28):
            if value != 42:
                interface(value)
            self.cmd("cmake", "--build", "out", "-j2")
            self.assertEqual(self.cmd("./out/probe").stdout, str(value))
            self.assertIn("no work to do", self.cmd("ninja", "-C", "out", "-n").stdout)

    def test_language_dialects(self):
        self.write("language.c", "typedef int vec __attribute__((vector_size(16)));\n"
                                 "int main(void){vec v={1,2,3,4}; typeof(v) x=v+v;"
                                 "return (int)({typeof(x[0]) n=x[1]; n;})!=4;}\n")
        self.write("language.cpp", "#include <expected>\n"
                                   "constexpr int val(){if consteval {return 21;} else {return 42;}}\n"
                                   "static_assert(val()==21);\nint main(){std::expected<int,int> x=val();"
                                   "return x.value()!=42;}\n")
        for cc, mode, src in [(CC, "-std=gnu23", "language.c"),
                              (CXX, "-std=c++23", "language.cpp")]:
            self.cmd(cc, mode, "-O2", "-Wall", "-Werror", src, "-o", "dialect")
            self.cmd("./dialect")

    def test_auxiliary_outputs_and_specs(self):
        self.write("define.specs", "*cpp:\n+ -DIGCC_SPECS_TEST=42\n\n")
        self.write("custom.c", "#if IGCC_SPECS_TEST != 42\n#error specs not used\n#endif\n")
        trace = self.cmd(CC, "-specs=define.specs", "-MD", "-c", "custom.c", IGCC_TRACE="1")
        self.assertIn("frontend=system", trace.stderr)
        trace = self.cmd(CC, "-MD", "-c", "-O2", "-fstack-usage", "-fdump-tree-optimized",
                         "unit.c", IGCC_TRACE="1")
        self.assertIn("cache=off", trace.stderr)
        self.assertIn("main", (self.work / "unit.su").read_text())
        self.assertEqual(len(list(self.work.glob("unit.c.*.optimized"))), 1)
        self.write("warn.c", "int f(void) { int unused; return 1; }\n")
        flags = ["-Wall", "-MD", "-c", "-fdiagnostics-color=never", "warn.c"]
        expected = self.cmd(C, *flags).stderr
        self.assertIn("unused", expected)
        for _ in range(2):
            self.assertEqual(self.cmd(CC, *flags).stderr, expected)

    def test_relocatable_and_static(self):
        self.cmd(CC, "-c", "unit.c")
        self.cmd(CC, "-r", "unit.o", "-o", "part.o")
        self.cmd(CC, "-static", "part.o", "-o", "program")
        self.assertNotIn("INTERP", self.cmd("readelf", "-l", "program").stdout)
        self.cmd("./program")
        for name in ["bfd", "lld", "gold", "mold"]:
            if shutil.which("ld." + name):
                self.cmd(CC, "part.o", "-o", "program", IGCC_LD=name)
                self.cmd("./program")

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

    @unittest.skipUnless(shutil.which("autoconf"), "requires autoconf")
    def test_autoconf(self):
        self.write("configure.ac", """AC_INIT([igcc-check], [1.0])
AC_PROG_CC
AC_PROG_CXX
AS_IF([test "x$GCC" != xyes], [AC_MSG_ERROR([could not identify GNU C])])
AS_IF([test "x$GXX" != xyes], [AC_MSG_ERROR([could not identify GNU C++])])
AC_LANG_PUSH([C++])
AC_RUN_IFELSE([AC_LANG_PROGRAM([[#include <string>]],
    [[return __GNUC__ != 14 || std::string("ok").size() != 2;]])],
    [], [AC_MSG_ERROR([could not run C++ test])])
AC_LANG_POP([C++])
AC_OUTPUT
""")
        self.cmd("autoconf")
        self.cmd("./configure")
        log = (self.work / "config.log").read_text()
        self.assertIn(CC, log)
        self.assertIn(CXX, log)

    @unittest.skipUnless(Path("/usr/lib/qt5/bin/qmake").exists(), "requires Qt5 qmake")
    def test_qmake(self):
        self.write("probe.cpp", (SUITE / "qt/main.cpp").read_text().replace("main.moc", "probe.moc"))
        self.write("probe.pro", "QT = core\nCONFIG += console c++17\n"
                                "TARGET = qmake_probe\nSOURCES += probe.cpp\n")
        self.cmd("/usr/lib/qt5/bin/qmake", "probe.pro", "QMAKE_CC="+CC,
                 "QMAKE_CXX="+CXX, "QMAKE_LINK="+CXX)
        output = self.cmd("make", "-j2").stdout
        self.assertIn(CXX, output)
        self.cmd("./qmake_probe")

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
        # Also cover projects relying solely on the names cc and c++.
        self.env.pop("CC")
        self.env.pop("CXX")
        self.write("CMakeLists.txt", """cmake_minimum_required(VERSION 3.20)
project(default_names LANGUAGES C CXX)
add_executable(cprog unit.c)
add_executable(cppprog unit.cpp)
""")
        config = self.cmd("cmake", "-S", ".", "-B", "default", "-G", "Ninja", PATH=path)
        self.assertEqual(config.stdout.count("compiler identification is GNU 14."), 2)
        data = (self.work / "default/CMakeCache.txt").read_text()
        for language in ("C", "CXX"):
            self.assertIn("CMAKE_"+language+"_COMPILER:FILEPATH=/usr/lib/igcc/bin/", data)
        self.cmd("cmake", "--build", "default", PATH=path)
        self.cmd("./default/cprog")
        self.assertEqual(self.cmd("./default/cppprog").stdout, "ok")


if __name__ == "__main__":
    unittest.main(argv=[a for a in sys.argv if a != "--installed"], verbosity=2)
