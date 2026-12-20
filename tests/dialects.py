#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise all Debian G++ 14 dialect spellings in an installed igcc package."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
INPUTS = ("library.cpp", "interface.hpp", "probe.cpp", "error.cpp")
LANG = {"98": 199711, "03": 199711, "11": 201103, "0x": 201103, "1y": 201402,
        "14": 201402, "1z": 201703, "17": 201703, "2a": 202002, "20": 202002,
        "2b": 202302, "23": 202302, "2c": 202400, "26": 202400}
DIALECTS = {family + "++" + s: (v, family == "c")
            for family in ("c", "gnu") for s, v in LANG.items()}
CASES = {name: (["-std="+name], v, strict) for name, (v, strict) in DIALECTS.items()}
CASES.update({"default": ([], 201703, False), "ansi": (["-ansi"], 199711, True),
              "last-wins": (["-std=c++20", "-std=gnu++11"], 201103, False),
              "long-option": (["--std=c++17"], 201703, True)})
STOCK = "/usr/bin/g++"
IGCC = "/usr/bin/ig++"
FLAGS = ["-frandom-seed=standards", "-fdiagnostics-color=never", "-fmessage-length=0"]
BUILD = ["-c", "probe.cpp", "-o", "probe.o", "-MD", "-MT", "probe.o", "-MF", "probe.d",
         "-O1", "-g", "-fvisibility=hidden", "-fvisibility-inlines-hidden", "-Wall", "-Wextra"]
SOURCE_SHA = "3f6d4360fafceaa56207cd9a6b50604153c2000b2514c87f276b5e1bdfc07425"


def require(ok, why):
    if not ok:
        raise ValueError(why)


def digest(data):
    return sha256(data).hexdigest()


def inputs():
    return {f: digest((HERE/"standards"/f).read_bytes()) for f in INPUTS}


def run(root, options_file, modes):
    raw = options_file.read_bytes()
    require(set(re.findall(r"^std=(\S*\+\+\S+)$", raw.decode(), re.M)) == set(DIALECTS),
            "c.opt changed: update all dialect cases")
    require(digest(raw) == SOURCE_SHA, "expected gcc/c-family/c.opt from Debian 14.2.0-19")
    require(Path(STOCK).samefile("/usr/bin/g++-14"), "need the default Debian 14 compiler")
    env = dict(PATH="/usr/bin:/bin", HOME=str(root), LC_ALL="C", TMPDIR=str(root),
               CCACHE_DIR=str(root/"cache"), CCACHE_CONFIGPATH="/dev/null",
               SOURCE_DATE_EPOCH="1700000000", IGCC_CACHE="0")

    def cmd(*args, mode="0", ok=True):
        p = subprocess.run(args, cwd=root, env=env | {"IGCC_CACHE": mode}, input=b"",
                           capture_output=True, timeout=180)
        require((p.returncode == 0) == ok, (args, p.returncode, p.stderr[-1000:]))
        return p.returncode, p.stdout, p.stderr

    def compare(args, ok=True):
        a = cmd(STOCK, *args, ok=ok)
        b = cmd(IGCC, *args, ok=ok)
        require(a == b, ("stdout/stderr or status differ", args, a[2][-350:], b[2][-350:]))
        return a

    def build(tool, flags, mode):
        paths = [root/s for s in ("probe.o", "probe.d")]
        for f in paths:
            f.unlink(missing_ok=True)
        result = cmd(tool, *flags, *BUILD, mode=mode)
        obj, deps = (f.read_bytes() for f in paths)
        require(obj.startswith(b"\x7fELF") and b"interface.hpp" in deps, "missing output")
        return result, obj, deps

    def stats():
        return {k: int(v) for k, v in
                (line.split() for line in cmd("ccache", "--print-stats")[1].splitlines())
                if k in (b"direct_cache_hit", b"preprocessed_cache_hit", b"cache_miss")}

    for name in INPUTS:
        shutil.copyfile(HERE/"standards"/name, root/name)
        os.utime(root/name, (1700000000, 1700000000))
    front = Path(cmd(IGCC, "-print-prog-name=cc1plus")[1].decode().strip())
    require(front.samefile("/usr/libexec/igcc/14/cc1plus"), "not using igcc")
    data = dict(schema=1, modes=modes, inputs=inputs(), source=digest(raw),
                compiler=cmd("dpkg-query", "-W", "-f=${Version}", "g++-14")[1].decode(),
                version=cmd("dpkg-query", "-W", "-f=${Version}", "igcc")[1].decode(),
                frontend=digest(front.read_bytes()), driver=digest(Path(IGCC).read_bytes()), rows={})
    for tool, name in ((STOCK, "gcc.o"), (IGCC, "igcc.o")):
        cmd(tool, *FLAGS, "-fvisibility=hidden", "-O2", "-std=c++98", "-c", "library.cpp", "-o", name)
    library = (root/"gcc.o").read_bytes()
    require(library == (root/"igcc.o").read_bytes(), "library object differs")
    data["library"] = digest(library)
    data["bad_option"] = digest(compare(["-std=c++invalid", "-fsyntax-only", "probe.cpp"], False)[2])
    baseline = {}
    macro_sets = {}
    for name, (opts, value, strict) in CASES.items():
        flags = [*FLAGS, *opts]
        _, macros, _ = compare([*flags, "-x", "c++", "-dM", "-E", "-"])
        require(f"#define __cplusplus {value}L".encode() in macros and
                (b"#define __STRICT_ANSI__ 1" in macros) == strict, (name, "language or extensions"))
        macro_sets[name] = set(macros.splitlines())
        if name == "last-wins":
            # GCC 14 retains coroutine support after switching the language back.
            extra = macro_sets[name] - macro_sets["gnu++11"]
            require(macro_sets["gnu++11"] <= macro_sets[name] and
                    extra == {b"#define __cpp_impl_coroutine 201902L"}, "different option history")
            data["retained"] = next(iter(extra)).decode()
        _, _, diagnostics = compare([*flags, "-fsyntax-only", "error.cpp"], False)
        require(b"error:" in diagnostics and b"missing" in diagnostics, "wrong failure")
        expected = baseline[name] = build(STOCK, flags, "0")
        require(build(IGCC, flags, "0") == expected, (name, "uncached object or dependencies differ"))
        runtime = f"{value} {int(strict)} 42 igcc\n".encode()
        # Link both ways with an object built in C++98. Each probe is byte-identical.
        for driver, lib in ((IGCC, "gcc.o"), (STOCK, "igcc.o")):
            cmd(driver, "-fuse-ld=bfd", "probe.o", lib, "-o", "probe")
            require(cmd("./probe") == (0, runtime, b""), (name, "mixed binary"))
        data["rows"][name] = dict(flags=opts, cplusplus=value, strict=strict,
                                  macros=digest(macros), diagnostics=digest(diagnostics),
                                  object=digest(expected[1]), dependencies=digest(expected[2]),
                                  output=runtime.decode().strip())
        print(name, value, "ISO" if strict else "GNU", flush=True)
    data["cache"] = {}
    for mode in modes:
        before = stats()
        for order in (CASES, reversed(CASES)):
            for name in order:
                flags = [*FLAGS, *CASES[name][0]]
                require(build(IGCC, flags, mode) == baseline[name], (name, mode, "cache mismatch"))
        after = stats()
        data["cache"][mode] = {k.decode(): after[k] - before.get(k, 0) for k in after}
        print(mode, data["cache"][mode], flush=True)
    return data

def check(data, info=None):
    require(data["schema"] == 1 and data["inputs"] == inputs() and data["source"] == SOURCE_SHA,
            "different probe sources")
    require(data["compiler"] == "14.2.0-19" and data["version"] and
            list(data["rows"]) == list(CASES), "incorrect baseline or missing modes")
    if info:
        lines = info.read_text().splitlines()
        require("igcc " + data["version"] == lines[0] and data["frontend"]+"  cc1plus" in lines,
                "wrong igcc package")
    digests = [data[k] for k in ("driver", "frontend", "library", "bad_option")]
    profile = {}
    for name, (opts, value, strict) in CASES.items():
        row = data["rows"][name]
        require((row["flags"], row["cplusplus"], row["strict"]) == (opts, value, strict), name)
        require(row["output"] == f"{value} {int(strict)} 42 igcc", (name, "runtime"))
        digests.extend(row[k] for k in ("macros", "diagnostics", "object", "dependencies"))
        if name == "last-wins":
            require(data["retained"] == "#define __cpp_impl_coroutine 201902L" and
                    row["macros"] != profile[value, strict], "missing G++ option history")
            continue
        require(row["macros"] == profile.setdefault((value, strict), row["macros"]),
                (name, "different macros for aliases"))
    require(len(set(profile.values())) == 14, "distinct dialects share predefines")
    require(all(re.fullmatch("[0-9a-f]{64}", h) for h in digests), "missing result hashes")
    require(data["modes"] in (["auto"], ["auto", "cpp"]) and list(data["cache"]) == data["modes"],
            "wrong cache policies")
    for name, counts in data["cache"].items():
        require(set(counts) == {"cache_miss", "direct_cache_hit", "preprocessed_cache_hit"} and
                all(isinstance(v, int) and v >= 0 for v in counts.values()) and
                sum(counts.values()) == len(CASES)*2 and counts["direct_cache_hit"] >= len(CASES)
                and counts["cache_miss"] >= len(profile), (name, counts))
    print(data["version"], len(DIALECTS), "spellings,", len(CASES), "configurations,", data["cache"])


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--run", type=Path, metavar="GCC_SOURCE",
                        help="installed Debian test only, pass the GCC source tree")
    parser.add_argument("--cpp", action="store_true", help="also test guarded preprocessor lookups")
    parser.add_argument("--info", type=Path, help="check build-info from the tested package")
    args = parser.parse_args()
    if args.run:
        require(not args.report.exists(), "use a new report")
        with TemporaryDirectory(prefix="igcc-dialects-") as tmp:
            result = run(Path(tmp), args.run/"gcc/c-family/c.opt", ["auto", "cpp"] if args.cpp else ["auto"])
        with args.report.open("x") as f:
            json.dump(result, f, indent=2)
            f.write("\n")
    saved = json.loads(args.report.read_text())
    if args.cpp:
        require("cpp" in saved["modes"], "missing cpp tests")
    check(saved, args.info)
