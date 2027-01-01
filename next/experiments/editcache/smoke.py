#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the extracted driver's public interface with no writes outside a temporary directory."""
from argparse import ArgumentParser
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

STOCK = Path("/usr/lib/igcc/toolchains/16/bin")
KEYS = ("direct_cache_hit", "preprocessed_cache_hit", "cache_miss")
SOURCE = '#include "options.h"\nint main(void) { return VISIBLE != 17; }\n'
DIALECTS = {
    "c": ["c89", "c99", "c11", "c17", "c23"],
    "cpp": [p+s for s in ("98", "03", "11", "14", "17", "20", "23", "26") for p in ("c++", "gnu++")],
}
CMAKE = """cmake_minimum_required(VERSION 3.20)
project(editcache LANGUAGES C CXX)
foreach(lang C CXX)
  if(NOT CMAKE_${lang}_COMPILER_ID STREQUAL "GNU" OR
     NOT CMAKE_${lang}_COMPILER_VERSION VERSION_EQUAL "16.2.0" OR
     CMAKE_${lang}_COMPILER_LAUNCHER)
    message(FATAL_ERROR "expected GCC 16.2.0")
  endif()
endforeach()
add_executable(use_c main.c)
add_executable(use_cxx main.cpp)
"""


def need(value, reason):
    if not value:
        raise ValueError(reason)


class Check:
    def __init__(self, bin_dir, root):
        self.bin, self.root = bin_dir, root
        cache = root/"cache"
        cache.mkdir(mode=0o700)
        config = cache/"ccache.conf"
        config.touch()
        self.env = dict(PATH="/usr/bin:/bin", HOME=str(root), LC_ALL="C", TMPDIR=str(root),
                        SOURCE_DATE_EPOCH="1750000000", CCACHE_DIR=str(cache), CCACHE_CONFIGPATH=str(config))

    def invoke(self, args, *, success=True, **kw):
        result = subprocess.run(args, env=self.env | kw, cwd=self.root, capture_output=True,
                                stdin=subprocess.DEVNULL, timeout=120)
        need(result.returncode == (0 if success else 1), "unexpected exit from "+Path(args[0]).name)
        return result.stdout, result.stderr

    def stats(self):
        counters = dict(s.split() for s in self.invoke(["ccache","--print-stats"])[0].decode().splitlines())
        return [int(counters[k]) for k in KEYS]

    def header(self, visible=17, other=1):
        (self.root/"options.h").write_text(f"#define VISIBLE {visible}\n#define OTHER {other}\n")

    def unit(self, driver, source, flags, **kw):
        files = [self.root/"one.o", self.root/"one.d"]
        for file in files:
            file.unlink(missing_ok=True)
        out, err = self.invoke([driver, *flags, "-MD", "-MT", "one.o", "-MF", "one.d",
                                "-o", "one.o", "-c", source], **kw)
        need(not out and not err, "unexpected compiler diagnostics")
        return tuple(path.read_bytes() for path in files)

    def language(self, suffix, dialects):
        self.header()
        tool = "gcc" if suffix == "c" else "g++"
        ordinary, candidate = STOCK/tool, self.bin/("i"+tool)
        source = "main."+suffix
        (self.root/source).write_text(SOURCE)
        for std in dialects:
            flags = ["-std="+std, "-O0", "-g", "-frandom-seed=probe"]
            expected = self.unit(ordinary, source, flags)
            need(self.unit(candidate, source, flags) == expected and
                 self.unit(candidate, source, flags) == expected, "dialect or restore mismatch")
        flags = ["-O2", "-frandom-seed=sample"]
        for level in ("-g", "-g3"):
            self.header()
            options = [*flags, level]
            original = self.unit(candidate, source, options)
            need(self.unit(ordinary, source, options) == original, "initial object")
            self.header(other=2)
            control = self.unit(ordinary, source, options)
            need(self.unit(candidate, source, options) == control, "unread macro mismatch")
            if level == "-g3":
                need(control[0] != original[0], "missing macro debug information")
            self.header(visible=21)
            edited = self.unit(candidate, source, options)
            need(self.unit(ordinary, source, options) == edited and edited[0] != original[0],
                 "active macro was not rebuilt")
            self.invoke([candidate, "one.o", "-o", "probe"])
            self.invoke(["./probe"], success=False)
        self.header()
        for mode in ("0","auto","1","preprocess","adaptive"):
            need(self.unit(candidate, source, flags, IGCC_CACHE=mode) ==
                 self.unit(ordinary, source, flags), "cache override changed output")
        bad = "bad."+suffix
        (self.root/bad).write_text("#define BAD() int value = ;\nBAD()\n")
        args = ["-MD", "-c", bad, "-o", "bad.o", "-fdiagnostics-color=never"]
        expected = self.invoke([ordinary, *args], success=False)
        need(b"BAD" in expected[1] and self.invoke([candidate, *args], success=False,
             CCACHE_NOCPP2="1", IGCC_CACHE="preprocess") == expected and
             not (self.root/"bad.o").exists(), "diagnostic or failed compile mismatch")

    def sequence(self):
        """Use one real tree with no deletion of previous objects between saves."""
        build = ["cmake", "--build", "build", "-j2"]
        before = self.stats()
        for ext, exe in (("c", "use_c"), ("cpp", "use_cxx")):
            # A new body invalidates only this source. Make the return value
            # observable, unlike a comment which can hit the preprocessor.
            source = self.root/("main."+ext)
            source.write_text(SOURCE.replace("17", "23"))
            out, err = self.invoke(build, IGCC_CACHE="adaptive", IGCC_TRACE="1")
            need((out+err).count(b"cache=depend ") == 1, "did not select dependency mode")
            self.invoke(["build/"+exe], success=False)
            now = self.stats()
            need([a-b for a,b in zip(now, before, strict=True)] == [0,0,1], "bad source edit")
            before = now

        # After a dependency-only insert there may be no preprocessor key
        # for that TU yet. A miss here is correct. The next neutral change
        # must find the preprocessed result, on the same cache.
        for attempt in range(2):
            self.header(other=10+attempt)
            out, err = self.invoke(build, IGCC_CACHE="adaptive", IGCC_TRACE="1")
            need((out+err).count(b"cache=preprocess ") == 2, "expected header policy")
            now = self.stats()
            delta = [a-b for a,b in zip(now, before, strict=True)]
            need(sum(delta) == 2 and delta[0] == 0, "bad header edit accounting")
            if attempt:
                need(delta == [0,2,0], "did not recover preprocessor hits")
            before = now
            for exe in ("use_c", "use_cxx"):
                self.invoke(["build/"+exe], success=False)

        # Force Ninja to run via the header even though a content-changing
        # source has an older mtime. The timestamp cannot authorize a hit.
        source = self.root/"main.cpp"
        source.write_text(SOURCE)
        os.utime(source, (1700000000, 1700000000))
        self.header(other=12)
        self.invoke(build, IGCC_CACHE="adaptive")
        self.invoke(["build/use_c"], success=False)
        self.invoke(["build/use_cxx"])
        self.header(visible=23)
        self.invoke(build, IGCC_CACHE="adaptive")
        self.invoke(["build/use_c"])
        self.invoke(["build/use_cxx"], success=False)

    def project(self):
        self.header()
        (self.root/"CMakeLists.txt").write_text(CMAKE)
        self.invoke(["cmake", "-S", ".", "-B", "build", "-G", "Ninja",
                     "-DCMAKE_C_COMPILER="+str(self.bin/"igcc"),
                     "-DCMAKE_CXX_COMPILER="+str(self.bin/"ig++")])
        for n in (1, 2):
            self.header(other=n)
            before = self.stats()
            self.invoke(["cmake", "--build", "build", "-j2"])
            after = self.stats()
            delta = [b-a for a,b in zip(before, after, strict=True)]
            need(delta == ([0,0,2] if n == 1 else [0,2,0]), "unexpected CMake cache counters")
            for exe in ("use_c","use_cxx"):
                self.invoke(["build/"+exe])
        self.sequence()
        out, _ = self.invoke(["ninja", "-C", "build"])
        need(b"no work to do" in out, "CMake not clean")


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("bin", type=Path)
    cli.add_argument("work", type=Path)
    a = cli.parse_args()
    with TemporaryDirectory(dir=a.work, prefix="compiler checks ") as directory:
        test = Check(a.bin.resolve(), Path(directory).resolve())
        for suffix, modes in DIALECTS.items():
            test.language(suffix, modes)
        test.project()
        print("dialects", sum(map(len, DIALECTS.values())), "CMake 2 targets, diagnostics 2, cache ok")


if __name__ == "__main__":
    main()
