#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare an installed GCC 16 build to the original compiler on identical inputs."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import re
import shutil
from subprocess import run
import sys
from tempfile import TemporaryDirectory

TEST = Path(__file__).resolve().parents[2]/"tests"
sys.path.insert(0, str(TEST))
from dialects import BUILD, CASES as GCC14_CASES, DIALECTS, FLAGS, INPUTS, digest, inputs, require

SOURCE_SHA = "4f2ce8e203572397aed66e9bd7f5d179b42ab788543a42ec84832f2ceae6332a"
CASES = GCC14_CASES | {"default": ([], 202002, False)}
PREFIX = Path("/usr/lib/igcc/toolchains/16")
BIN = Path(os.environ.get("IGCC_BINDIR", "/usr/bin"))
GXX = str(BIN/"ig++")


def environment(tmp):
    return dict(PATH="/usr/bin:/bin", HOME=str(tmp), LC_ALL="C", TMPDIR=str(tmp),
                CCACHE_DIR=str(tmp/"cache"), CCACHE_CONFIGPATH="/dev/null",
                SOURCE_DATE_EPOCH="1700000000", IGCC_CACHE="0")


def exercise(tmp, source, original, older, check_cache):
    raw = (source/"gcc/c-family/c.opt").read_bytes()
    require(set(re.findall(r"^std=(\S*\+\+\S+)$", raw.decode(), re.M)) == set(DIALECTS)
            and digest(raw) == SOURCE_SHA, "update GCC 16.2 option manifest")
    for name in INPUTS:
        shutil.copyfile(TEST/"standards"/name, tmp/name)
        os.utime(tmp/name, (1700000000, 1700000000))
    env = environment(tmp)
    oldenv = {}

    def cmd(*args, ok=True, mode="0", settings=None):
        p = run(args, cwd=tmp, env=env | {"IGCC_CACHE": mode} | (settings or {}),
                input=b"", capture_output=True, timeout=180)
        if ok is not None:
            require((p.returncode == 0) == ok, (args, p.returncode, p.stderr[-1200:]))
        return p.returncode, p.stdout, p.stderr

    # Both use the same installed headers and driver. Override only the
    # compiler executable for the control, avoiding prefix changes in .d/.o.
    ref = tmp/"reference"
    ref.mkdir()
    original = original.resolve()
    (ref/"cc1plus").symlink_to(original)
    plain = [str(PREFIX/"bin/g++"), "-B" + str(ref) + "/"]
    candidate = [GXX]
    front = Path(cmd(GXX, "-print-prog-name=cc1plus")[1].decode().strip())
    control = Path(cmd(*plain, "-print-prog-name=cc1plus")[1].decode().strip())
    target = cmd(GXX, "-dumpmachine")[1].decode().strip()
    require(front.samefile(PREFIX/"libexec/gcc"/target/"16/cc1plus"), "foreign frontend")
    require(control.samefile(original), "foreign reference")
    require(cmd(GXX, "-dumpfullversion")[1] == b"16.2.0\n", "wrong driver")
    runtime = PREFIX/"lib/gcc"/target/"16"
    require((runtime/"libstdc++.so.6").exists(), "missing C++ runtime")
    env["LD_LIBRARY_PATH"] = str(runtime)
    data = dict(schema=1, target=target, version="16.2.0", source=SOURCE_SHA, inputs=inputs(),
                driver=digest(Path(GXX).read_bytes()), frontend=digest(front.read_bytes()),
                reference=digest(original.read_bytes()), rows={}, old={}, links=[], cache={})

    def compare(args, ok=True):
        a = cmd(*plain, *args, ok=ok)
        b = cmd(*candidate, *args, ok=ok)
        require(a == b, (args, "different diagnostics, output or status", a[2][-400:], b[2][-400:]))
        return b

    def compile_probe(tool, flags, mode="0"):
        paths = [tmp/name for name in ("probe.o", "probe.d")]
        for f in paths:
            f.unlink(missing_ok=True)
        result = cmd(*tool, *flags, *BUILD, mode=mode)
        obj, dep = (f.read_bytes() for f in paths)
        require(obj.startswith(b"\x7fELF") and b"interface.hpp" in dep, "missing object/deps")
        return result, obj, dep

    for tool, lib in ((plain, "plain.o"), (candidate, "native.o")):
        cmd(*tool, *FLAGS, "-O2", "-std=c++98", "-c", "library.cpp", "-o", lib)
    require((tmp/"plain.o").read_bytes() == (tmp/"native.o").read_bytes(), "C++98 object differs")
    data["bad_option"] = digest(compare(["-std=c++invalid", "-fsyntax-only", "probe.cpp"], False)[2])
    baseline = {}
    for name, (opts, value, strict) in CASES.items():
        flags = FLAGS + opts
        _, macros, _ = compare([*flags, "-x", "c++", "-dM", "-E", "-"])
        require(f"#define __cplusplus {value}L".encode() in macros and
                (b"#define __STRICT_ANSI__ 1" in macros) == strict, (name, "language"))
        _, _, diagnostics = compare([*flags, "-fsyntax-only", "error.cpp"], False)
        require(b"error:" in diagnostics and b"missing" in diagnostics, name)
        saved = baseline[name] = compile_probe(plain, flags)
        actual = compile_probe(candidate, flags)
        require(actual == saved, (name, "different results", [x == y for x, y in zip(actual, saved)]))
        runtime_text = f"{value} {int(strict)} 42 igcc\n".encode()
        for tool, lib in ((candidate, "plain.o"), (plain, "native.o")):
            cmd(*tool, "probe.o", lib, "-o", "probe")
            require(cmd("./probe") == (0, runtime_text, b""), (name, "mixed binary"))
        data["rows"][name] = dict(flags=opts, cplusplus=value, strict=strict, macros=digest(macros),
                                  diagnostics=digest(diagnostics), object=digest(saved[1]),
                                  dependencies=digest(saved[2]), output=runtime_text.decode().strip())
        print(name, value, "ISO" if strict else "GNU", flush=True)

    if check_cache:
        def stats():
            return {k.decode(): int(v) for k, v in (x.split() for x in
                    cmd("ccache", "--print-stats")[1].splitlines())
                    if k in (b"direct_cache_hit", b"preprocessed_cache_hit", b"cache_miss")}
        before = stats()
        for order in (CASES, reversed(CASES)):
            for name in order:
                require(compile_probe(candidate, FLAGS + CASES[name][0], "auto") == baseline[name],
                        (name, "cache corrupted compile result"))
        data["cache"] = {k: v - before.get(k, 0) for k, v in stats().items()}
        print("cache", data["cache"], flush=True)

    # A genuine installed compiler, not only its __GNUC__ macro, must be
    # selected, including its dialect rejections, headers, and ABI flags.
    for arg in older:
        ver, _, folder = arg.partition("=")
        require(ver in ("13", "14", "15") and ver not in oldenv, arg)
        folder = Path(folder or "/usr/bin").resolve()
        options = dict(IGCC_COMPAT_BIN=str(folder))
        oldenv[ver] = options | {"IGCC_GCC": ver}
        tool = str(folder/f"g++-{ver}")
        selected = str(BIN/f"ig++-{ver}")
        version = cmd(tool, "-dumpfullversion")[1].decode().strip()
        require(version.startswith(ver + "."), (ver, version))
        for name in ("gcc", "g++"):
            root = folder/(name+"-"+ver)
            probe = "-print-prog-name=cc1plus" if name == "g++" else "-print-prog-name=cc1"
            for opt in ("-dumpfullversion", "-dumpmachine", probe, "-print-search-dirs"):
                require(cmd(BIN/("i"+name), opt, settings=oldenv[ver]) ==
                        cmd(BIN/("i"+name+"-"+ver), opt, settings=options) == cmd(root, opt), (ver, opt))
        modes = {}
        for key, (opts, _, _) in CASES.items():
            flags = [*opts, "-x", "c++", "-dM", "-E", "-"]
            actual = cmd(selected, *flags, settings=options, ok=None)
            require(actual == cmd(tool, *flags, ok=None), (ver, key, "selector differs"))
            require(actual[0] in (0, 1), (ver, key, "unexpected status"))
            if actual[0] != 0:
                require(b"unrecognized" in actual[2] and key.endswith(("2c", "26")), (ver, key))
            modes[key] = actual[0]
        for key in ("c++98", "gnu++11", "c++14", "gnu++17", "c++20", "c++23"):
            flags = FLAGS + CASES[key][0]
            expected = compile_probe([tool], flags)
            with_env = ["env", f"IGCC_COMPAT_BIN={folder}", selected]
            require(expected == compile_probe(with_env, flags), (ver, key, "legacy object"))
        data["old"][ver] = dict(version=version, status=modes, objects=6)
        print("GCC", version, "accepted", list(modes.values()).count(0), "of", len(CASES), flush=True)

    # Non-LTO C++ objects. Each pair is linked by the consumer's driver
    # against a common 16.2 runtime. Exercise both libstdc++ string ABIs.
    compilers = oldenv | {"16": {}}
    for abi in (0, 1):
        for ver, settings in compilers.items():
            for src, mode in (("library", "c++98"), ("probe", "c++20")):
                cmd(GXX, *FLAGS, "-std="+mode, "-O2", f"-D_GLIBCXX_USE_CXX11_ABI={abi}",
                    "-c", src+".cpp", "-o", src+ver+".o", settings=settings)
        for builds in compilers:
            for uses, settings in compilers.items():
                cmd(GXX, "-L"+str(runtime), "probe"+uses+".o", "library"+builds+".o", "-o", "mix",
                    settings=settings)
                require(cmd("./mix") == (0, b"202002 1 42 igcc\n", b""), (abi, builds, uses))
                data["links"].append([abi, builds, uses])
    return data


def verify(data, info=None):
    require(data["schema"] == 1 and data["source"] == SOURCE_SHA and data["inputs"] == inputs(),
            "changed input files")
    require(data["version"] == "16.2.0" and list(data["rows"]) == list(CASES), "missing cases")
    digests = [data[k] for k in ("driver", "frontend", "reference", "bad_option")]
    if info:
        lines = info.read_text().splitlines()
        for item, name in (("driver", "igcc"), ("frontend", "cc1plus")):
            require(data[item]+"  "+name in lines, (item, "different package"))
        require("target "+data["target"] in lines, "wrong target")
    for name, (opts, value, strict) in CASES.items():
        row = data["rows"][name]
        require((row["flags"], row["cplusplus"], row["strict"]) == (opts, value, strict), name)
        require(row["output"] == f"{value} {int(strict)} 42 igcc", (name, "runtime"))
        digests.extend(row[k] for k in ("macros", "diagnostics", "object", "dependencies"))
    require(all(re.fullmatch("[0-9a-f]{64}", h) for h in digests), "result hash missing")
    if data["cache"]:
        stats = data["cache"]
        require(sum(stats.values()) == 2*len(CASES) and stats["direct_cache_hit"] >= len(CASES)
                and stats["cache_miss"] >= 14, stats)
    for v, row in data["old"].items():
        require(v in ("13", "14", "15") and row["version"].startswith(v+".") and row["objects"] == 6
                and list(row["status"]) == list(CASES) and all(s == 0 or (s == 1 and k.endswith(("2c", "26")))
                    for k, s in row["status"].items()), (v, "old compiler"))
    versions = list(data["old"]) + ["16"]
    require(data["links"] == [[abi, a, b] for abi in (0, 1) for a in versions for b in versions],
            "incomplete mixed-object test")
    print(data["target"], data["version"], len(CASES), "configurations,", len(data["links"]),
          "links,", data["cache"])


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("report", type=Path)
    p.add_argument("--source", type=Path, help="GNU GCC 16.2 source tree, omit for offline checks")
    p.add_argument("--original", type=Path, help="vanilla cc1plus executable")
    p.add_argument("--older", nargs="*", default=[], metavar="MAJOR[=/absolute/bin]")
    p.add_argument("--cache", action="store_true")
    p.add_argument("--info", type=Path, help="installed build-info to verify")
    args = p.parse_args()
    if args.source:
        if not args.original or args.report.exists():
            p.error("specify --original and a fresh report")
        with TemporaryDirectory(prefix="igcc-cpp-") as work:
            result = exercise(Path(work), args.source, args.original, args.older, args.cache)
        verify(result, args.info)
        with args.report.open("x") as f:
            json.dump(result, f, indent=2)
            f.write("\n")
    else:
        verify(json.loads(args.report.read_text()), args.info)
