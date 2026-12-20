#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check actual version-pinned C and C++ drivers through CMake, IPO and CTest."""
from argparse import ArgumentParser
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

PROJECT = Path(__file__).resolve().parents[2]/"tests/cmake"
BIN = Path(os.environ.get("IGCC_BINDIR", "/usr/bin"))
PREFIX = Path("/usr/lib/igcc/toolchains/16")


def require(ok, why):
    if not ok:
        raise ValueError(why)


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def exercise(work, earlier):
    data = {"schema": 1, "wrapper": sha(BIN/"igcc"), "versions": {}}
    for option in [*earlier, "16"]:
        major, _, folder = option.partition("=")
        require(major in ("13", "14", "15", "16") and major not in data["versions"], option)
        folder = Path(folder or "/usr/bin").resolve(strict=True)
        target = work/major
        direct = PREFIX/"bin" if major == "16" else folder
        # A conflicting selector proves that the version in the filename wins.
        env = dict(LC_ALL="C", PATH="/usr/bin:/bin", HOME=str(work), TMPDIR=str(work),
                   IGCC_COMPAT_BIN=str(folder), IGCC_GCC="14" if major == "16" else "16",
                   IGCC_CACHE="0", CCACHE_DISABLE="1", IGCC_PIPE="0")

        def cmd(*args):
            proc = subprocess.run(args, cwd=work, env=env, text=True, capture_output=True, timeout=180)
            if proc.returncode:
                raise RuntimeError((major, args, proc.returncode, proc.stdout[-1500:], proc.stderr[-1600:]))
            return proc.stdout.strip()

        options = ["-DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON", "-DCMAKE_UNITY_BUILD=OFF",
                   "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON", "-DIGCC_TEST_MAJOR="+major,
                   "-DCMAKE_BUILD_TYPE=Release"]
        record = {}
        for lang, name, front in (("C", "gcc", "cc1"), ("CXX", "g++", "cc1plus")):
            alias = BIN/("i"+name+"-"+major)
            real = direct/(name if major == "16" else name+"-"+major)
            version = cmd(alias, "-dumpfullversion")
            require(version.split(".")[0] == major and version == cmd(real, "-dumpfullversion"), version)
            program = Path(cmd(alias, "-print-prog-name="+front))
            require(program.is_absolute() and program.samefile(cmd(real, "-print-prog-name="+front)), front)
            triple = cmd(alias, "-dumpmachine")
            require(triple == cmd(real, "-dumpmachine"), triple)
            if major == "16":
                env["LD_LIBRARY_PATH"] = str(PREFIX/"lib/gcc"/triple/"16")
            record[lang] = dict(version=version, target=triple, driver=sha(real), program=sha(program))
            options.append(f"-DCMAKE_{lang}_COMPILER={alias}")
        cmd("cmake", "-S", PROJECT, "-B", target, "-G", "Ninja", *options)
        for lang in record:
            entry, = (target/"CMakeFiles").glob("*/CMake"+lang+"Compiler.cmake")
            text = entry.read_text()
            for key, value in (("ID", "GNU"), ("VERSION", record[lang]["version"])):
                require(f'set(CMAKE_{lang}_COMPILER_{key} "{value}")' in text, (major, lang, key))
        commands = json.loads((target/"compile_commands.json").read_text())
        require(len(commands) == 3 and all("cmake_pch" not in row["command"] for row in commands), major)
        ipo = [Path(row["file"]).name for row in commands if "-flto" in row["command"]]
        require(sorted(ipo) == ["bridge.cpp", "core.c"], (major, ipo))
        cmd("cmake", "--build", target, "-j2")
        result = cmd("ctest", "--test-dir", target, "--no-tests=error", "--output-on-failure")
        require("100% tests passed" in result and "out of 1" in result, result)
        data["versions"][major] = dict(compilers=record, ipo=sorted(ipo), tests=1)
        print(major, "CMake C/C++ GNU", record["C"]["version"], "IPO, mixed libraries and CTest OK")
    return data


def check(data, info):
    require(data["schema"] == 1 and "16" in data["versions"], "missing native GCC")
    lines = info.read_text().splitlines() if info else []
    if info:
        require(data["wrapper"]+"  igcc" in lines, "different driver")
    triples = set()
    for major, entry in data["versions"].items():
        require(major in ("13", "14", "15", "16") and entry["ipo"] == ["bridge.cpp", "core.c"]
                and entry["tests"] == 1, major)
        for lang, driver, front in (("C", "gcc", "cc1"), ("CXX", "g++", "cc1plus")):
            row = entry["compilers"][lang]
            require(row["version"].split(".")[0] == major and all(re.fullmatch(r"[0-9a-f]{64}", row[k])
                    for k in ("driver", "program")), row)
            triples.add(row["target"])
            if major == "16":
                require(row["version"] == "16.2.0", row["version"])
                if info:
                    require(row["driver"]+"  "+driver in lines and row["program"]+"  "+front in lines, lang)
    require(len(triples) == 1, triples)
    print(next(iter(triples)), "CMake + CTest with", *data["versions"])


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("path", type=Path)
    p.add_argument("--older", nargs="*", metavar="N[=/absolute/bin]", help="run new tests, omit to verify")
    p.add_argument("--info", type=Path)
    args = p.parse_args()
    if args.older is None:
        check(json.loads(args.path.read_text()), args.info)
    else:
        if args.path.exists() or any(opt.partition("=")[0] == "16" for opt in args.older):
            p.error("use a fresh report and select only 13, 14 or 15 with --older")
        with tempfile.TemporaryDirectory(prefix="igcc-cmake-") as tmp:
            data = exercise(Path(tmp), args.older)
        check(data, args.info)
        with args.path.open("x") as out:
            json.dump(data, out, indent=2)
            out.write("\n")
