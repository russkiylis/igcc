#!/usr/bin/env python3
"""Compile real libcpp on AArch64 with and without the Linux x86-64 change."""
from argparse import ArgumentParser
from pathlib import Path
import json
import platform
import re
import subprocess as sp
import tempfile

from scan import HERE, LEX, digest, require


def check(work, temp, patch):
    src = work / "src"
    inc = src / "libcpp"
    lex = inc / "lex.cc"
    require(platform.machine() == "aarch64", "run natively on ARM64")
    require(digest(lex) == LEX, "unexpected lex.cc")
    (temp/"libcpp").mkdir()
    local = temp/"libcpp/lex.cc"
    results = {}
    flags = ["-std=gnu++17", "-O3", "-fno-rtti", "-fno-exceptions", "-ffunction-sections",
             "-fdata-sections", '-DPACKAGE_SUFFIX="-14"', "-Ilibcpp", "-I"+str(work/"build/libcpp"),
             "-I"+str(inc), "-I"+str(src/"include"), "-I"+str(inc/"include")]
    data = dict(source=LEX, patch=digest(patch), host=platform.machine(), compilers=results)
    harness = HERE.parent/"lexer/scan.cc"
    data["harness"] = digest(harness)
    for cc in ("clang++-19", "g++-14"):
        def run(*args):
            return sp.check_output([*args], cwd=temp)
        record = results[cc] = dict(compiler=run(cc, "--version").decode().splitlines()[0])
        for variant in ("original", "modified"):
            local.write_bytes(lex.read_bytes())
            if variant == "modified":
                run("patch", "--batch", "--fuzz=0", "-p1", "-i", patch)
                require(digest(local) != LEX, "patch was not applied")
            code = run(cc, *flags, "-E", "-P", "libcpp/lex.cc")
            require(b"igcc_line_" not in code and b"__builtin_ia32" not in code, "unexpected x86 code")
            if variant == "original":
                before = code
            else:
                line = rb'(fancy_abort\s*\("libcpp/lex\.cc", )([0-9]+)(, __FUNCTION__\))'
                delta = local.read_bytes().count(b"\n") - lex.read_bytes().count(b"\n")
                def renumber(match):
                    return match[1] + str(int(match[2])+delta).encode() + match[3]
                adjusted, count = re.subn(line, renumber, before)
                require(code == adjusted and count > 0, "unexpected preprocessed code change")
                record.update(changed_line_numbers=count, line_delta=delta)
            run(cc, *flags, "-c", "libcpp/lex.cc", "-o", "lex.o")
            require(b"AArch64" in run("readelf", "-h", "lex.o"), "wrong object machine")
            run(cc, *flags, harness, "-Wl,--gc-sections", "-o", "scan")
            cases = int(run("./scan"))
            require(cases == 48*65*5*4, "native boundary count")
            record[variant] = dict(cases=cases, lex_object=digest(temp/"lex.o"),
                                   test_binary=digest(temp/"scan"))
        record["identical"] = record["original"] == record["modified"]
        require(record["original"]["test_binary"] == record["modified"]["test_binary"], "scanner changed")
        print(cc, cases, "cases, scanner binary equal, line shifts:", record["changed_line_numbers"])
    return data


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("work", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--patch", type=Path, default=HERE/"dispatch.patch")
    args = p.parse_args()
    with tempfile.TemporaryDirectory(prefix="arm-libcpp-") as folder:
        results = check(args.work.resolve(), Path(folder), args.patch.resolve())
    args.out.write_text(json.dumps(results, indent=2)+"\n")


if __name__ == "__main__":
    main()
