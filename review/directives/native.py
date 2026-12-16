#!/usr/bin/env python3
"""Replay the directives-only callback in a temporary native GCC 14 libcpp on Darwin arm64."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
from cases import cases, INCLUDE
from check import HERE, digest
from terminal import body, edges

sys.path.insert(0, str(HERE.parent / "lexer"))
from check_patch import C, CPP, CONFIG, LEX, MAP, HEADER

RAW = HERE / "raw-end.patch"
TERMINAL = HERE / "terminal-cr.patch"


def variants(src, tmp):
    cpp = src / "libcpp"
    if [digest((cpp / file).read_bytes()) for file in ("lex.cc", "line-map.cc", "include/line-map.h")] != [LEX, MAP, HEADER]:
        raise ValueError("Expected GCC 14.2.0-19")
    original = (cpp / "lex.cc").read_bytes()
    path = tmp / "libcpp/lex.cc"
    path.parent.mkdir()

    def apply(*patches):
        path.write_bytes(original)
        for reverse in (False, True):
            for patch in reversed(patches) if reverse else patches:
                subprocess.run(["patch", "-F0", "-p1", *(["-R"] if reverse else []), "-i", patch],
                               cwd=tmp, check=True, stdout=subprocess.PIPE)
            if not reverse:
                result = path.read_bytes()
        if path.read_bytes() != original or result == original:
            raise ValueError("Patch round trip failed")
        return result

    raw = apply(RAW)
    terminal = apply(RAW, TERMINAL)
    if terminal != apply(TERMINAL, RAW):
        raise ValueError("Patches not independent")
    naive = raw.replace(rb"if (limit[-1] != '\n')", rb"if (limit[-1] != '\n' && limit[-1] != '\r')")
    if naive == raw or naive == terminal:
        raise ValueError("Missing one-line counterexample")
    return dict(original=original, raw=raw, naive=naive, terminal=terminal)


def build(src, tmp, sanitize):
    if (platform.system(), platform.machine()) != ("Darwin", "arm64"):
        raise ValueError("Use check.py and terminal.py on Debian")
    sources = variants(src, tmp)
    cpp = src / "libcpp"
    (tmp / "config.h").write_text(CONFIG)
    (tmp / "localedir.h").write_text('#define LOCALEDIR ""\n')
    extra = ["-fsanitize=address,undefined", "-fno-omit-frame-pointer"] if sanitize else []
    flags = ["-I.", "-I" + str(src / "include"), "-I" + str(cpp / "include"), "-I" + str(cpp),
             "-O2", "-Wno-deprecated-declarations", "-Wno-format-security", *extra, "-c"]
    for name, source in sources.items():
        (tmp / (name + ".cc")).write_bytes(source)
    subprocess.run(["clang", "-std=gnu17", "-DHAVE_CONFIG_H", *flags,
                    *[src / "libiberty" / (n + ".c") for n in C.split()]], cwd=tmp, check=True)
    subprocess.run(["clang++", "-std=gnu++17", *flags, HERE / "probe.cc",
                    *[cpp / (n + ".cc") for n in CPP.split()], *[n + ".cc" for n in sources]],
                   cwd=tmp, check=True)
    objects = [n + ".o" for n in (CPP + " " + C + " probe").split()]
    for name in sources:
        subprocess.run(["clang++", *extra, "-o", name, *objects, name + ".o"], cwd=tmp, check=True)
    return dict(sources={k: digest(v) for k, v in sources.items()}, flags=extra,
                patches=[digest(p.read_bytes()) for p in (RAW, TERMINAL)],
                probe=digest((HERE / "probe.cc").read_bytes()),
                compiler=subprocess.check_output(["clang++", "--version"], text=True).splitlines()[0],
                machine=platform.machine(), os=platform.platform())


def probe(tmp, version, case, work):
    env = dict(os.environ, ASAN_OPTIONS="detect_leaks=0", UBSAN_OPTIONS="halt_on_error=1")
    command = [tmp / version, "test.cc", *getattr(case, "flags", ())]
    result = subprocess.run(command, cwd=work, env=env, capture_output=True, timeout=20)
    match = re.search(rb"lines=(\d+)\n\Z", result.stderr)
    if result.returncode not in (0, 1) or not match or b"Sanitizer" in result.stderr:
        raise ValueError((version, case.name, result.returncode, result.stderr[:1200]))
    return dict(code=result.returncode, lines=int(match[1]), body=result.stdout.decode("ascii"),
                diagnostic=result.stderr[:match.start()].decode("ascii"))


def validate(report):
    inputs = [*cases(), *edges()]
    if len(inputs) != len(report["rows"]):
        raise ValueError("Unexpected case count")
    for case in inputs:
        row = report["rows"][case.name]
        original = body(case, "before") if case.header.endswith(b"\r") else case.predicted("before")
        expected = dict(original=original, raw=body(case, "before"),
                        terminal=body(case, "after"), naive=None if case.kind == "invalid" else case.expected())
        for version, payload in expected.items():
            result = row[version]
            if result["code"] != int(payload is None):
                raise ValueError((case.name, version, result))
            if payload is None:
                if not result["diagnostic"]:
                    raise ValueError((case.name, version, "missing diagnostic"))
                continue
            if payload != result["body"].encode("ascii"):
                raise ValueError((case.name, version, "wrong bytes", result))
            lines = len(re.findall(rb"\r\n|[\r\n]", payload))
            if (version != "terminal" and case.header.endswith(b"\r")
                    and case.source.partition(INCLUDE)[2].startswith(b"\n")):
                # Separate callbacks count the CR and the LF independently.
                # Joining their bytes accidentally creates CRLF.
                lines += 1
            if result["lines"] != lines:
                raise ValueError((case.name, version, "wrong line count", lines, result))
        if case.kind == "invalid" and any(result != row["original"] for result in row.values()):
            raise ValueError((case.name, "malformed input changed"))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path, help="trusted GCC source tree with include, libcpp, libiberty")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="directives-") as directory:
        root = Path(directory)
        report = build(args.src.resolve(), root, args.sanitize)
        report["rows"] = {}
        for index, sample in enumerate([*cases(), *edges()]):
            # uR and UR are different C++ prefixes on case-insensitive APFS.
            cwd = root / f"{index}-{sample.name}"
            cwd.mkdir()
            sample.write(cwd)
            report["rows"][sample.name] = {
                name: probe(root, name, sample, cwd) for name in report["sources"]}
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="ascii")
    validate(report)
    print(len(report["rows"]), "inputs checked across", len(report["sources"]), "libcpp builds")
