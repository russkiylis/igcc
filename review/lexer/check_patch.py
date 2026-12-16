#!/usr/bin/env python3
"""Build a standalone GCC 14 libcpp on Apple silicon, check the patch and optionally replay a Qt file."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import platform
import statistics
import subprocess
import tempfile

import bidi

HERE = Path(__file__).resolve().parent
PATCH = HERE / "token-range.patch"
BIDI = HERE / "bidi-named.patch"
LEX = "59a97e1755b73314b2fd987e80f563eab0c341eb24b960f82ddde20dc146acf0"
MAP = "398e05818ceda337d48716efb2792e1ef079407c4e2e4a935f94cb167510ae8e"
HEADER = "64065aebabd789d7e8c75790b96bc1ba1c2fc1d43e5054ef57418131f121fd9a"
CPP = "charset directives errors expr files identifiers init line-map macro mkdeps pch symtab traditional"
C = ("concat filename_cmp fopen_unlocked hashtab hex lbasename lrealpath md5 obstack safe-ctype spaces "
     "vprintf-support xasprintf xexit xmalloc xmemdup xstrdup xstrerror xstrndup xvasprintf")
# This small, explicit configuration targets only the standalone Darwin client.
HAVE = """ALLOCA_H ALLOCA DECL_ABORT DECL_ASPRINTF DECL_ERRNO DECL_GETOPT DECL_VASPRINTF
FCNTL_H INTTYPES_H LIMITS_H LOCALE_H MEMORY_H STDDEF_H STDINT_H STDLIB_H STRINGS_H STRING_H
SYS_FILE_H SYS_STAT_H SYS_TYPES_H UINTPTR_T UNISTD_H ERRNO_H REALPATH SYS_PARAM_H STRERROR"""
CONFIG = """#define SIZEOF_DEV_T 4
#define SIZEOF_INO_T 8
#define SIZEOF_INT 4
#define SIZEOF_LONG 8
#define STDC_HEADERS 1
#define TIME_WITH_SYS_TIME 1
#define CHECKING_P 0
#define ENABLE_CANONICAL_SYSTEM_HEADERS 0
""" + "".join("#define HAVE_" + x + " 1\n" for x in HAVE.split())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def instrument(source):
    # Never put the probes into the cc1plus binary used by timing.py.
    entry = "_cpp_clean_line (cpp_reader *pfile)\n{"
    end = "  buffer->next_line = s + 1;"
    header = '#include "internal.h"'
    search = "s = search_line_fast (s, buffer->rlimit);"
    edits = {header: header + "\nextern unsigned long long calls, searches, slow_lines, max_notes, ranges, hits;",
             entry: entry + "\n  ++calls;", search: "++searches; " + search,
             "    slow_path:": "    slow_path:\n      ++slow_lines;",
             end: end + "\n  if (buffer->notes_used > max_notes) max_notes = buffer->notes_used;",
             "      source_range tok_range;": "      ++ranges; source_range tok_range;",
             "++set->m_num_optimized_ranges;": "++hits; ++set->m_num_optimized_ranges;"}
    for before, after in edits.items():
        if source.count(before) != 1:
            raise ValueError("Source no longer matches " + before)
        source = source.replace(before, after)
    return source


def build(src, tmp, qt):
    if (platform.system(), platform.machine()) != ("Darwin", "arm64"):
        raise ValueError("This standalone configuration is for macOS arm64. Use relink.py on Debian.")
    cpp = src / "libcpp"
    if (digest(cpp / "lex.cc"), digest(cpp / "line-map.cc"), digest(cpp / "include/line-map.h")) != (LEX, MAP, HEADER):
        raise ValueError("Expected GCC 14.2.0-19 sources")
    patched = tmp / "libcpp/lex.cc"
    patched.parent.mkdir()
    original = (cpp / "lex.cc").read_bytes()
    def apply(patch):
        patched.write_bytes(original)
        subprocess.run(["patch", "-F0", "-p1", "-i", patch], cwd=tmp, check=True, stdout=subprocess.PIPE)
        candidate = patched.read_bytes()
        subprocess.run(["patch", "-R", "-F0", "-p1", "-i", patch], cwd=tmp, check=True, stdout=subprocess.PIPE)
        if patched.read_bytes() != original or candidate == original:
            raise ValueError("Patch round trip failed")
        return candidate

    data = apply(PATCH)
    fix = apply(BIDI)
    (tmp / "config.h").write_text(CONFIG)
    (tmp / "localedir.h").write_text('#define LOCALEDIR ""\n')
    flags = ["-I.", "-I" + str(src / "include"), "-I" + str(cpp / "include"), "-I" + str(cpp),
             "-O2", "-Wno-deprecated-declarations", "-Wno-format-security", "-c"]
    # The linker removes unused libcpp entry points from this isolated test.
    subprocess.run(["clang++", "-std=gnu++17", *flags[:-1], "-Wl,-dead_strip",
                    HERE / "scan.cc", "-o", "scan"], cwd=tmp, check=True)
    checked = int(subprocess.check_output([tmp / "scan"]))
    if checked != 48 * 65 * 5 * 4:
        raise ValueError("Incomplete scanner comparison")
    sources = {"base": original, "candidate": data, "bidi": fix}
    if qt:
        sources["count"] = instrument(data.decode()).encode()
    for name, code in sources.items():
        (tmp / (name + ".cc")).write_bytes(code)
    subprocess.run(["clang", "-std=gnu17", "-DHAVE_CONFIG_H", *flags,
                    *[src / "libiberty" / (n + ".c") for n in C.split()]], cwd=tmp, check=True)
    subprocess.run(["clang++", "-std=gnu++17", *flags, HERE / "probe.cc",
                    *[cpp / (n + ".cc") for n in CPP.split()], *[n + ".cc" for n in sources]],
                   cwd=tmp, check=True)
    common = [n + ".o" for n in (CPP + " " + C + " probe").split()]
    for name in sources:
        subprocess.run(["clang++", "-o", name, *common, name + ".o"], cwd=tmp, check=True)
    return dict(source=LEX, scanner_cases=checked, patch=digest(PATCH), candidate=sha256(data).hexdigest(),
                bidi_patch=digest(BIDI), bidi_candidate=sha256(fix).hexdigest(),
                compiler=subprocess.check_output(["clang++", "--version"], text=True).splitlines()[0],
                machine=platform.machine(), os=platform.platform())


def run(tmp, program, source, *, bits=5, trigraphs=0, preprocessed=0, mode="trace"):
    args = [tmp / program, source, str(bits), str(trigraphs), str(preprocessed), mode]
    p = subprocess.run(args, cwd=tmp, capture_output=True, timeout=30)
    if p.returncode or not p.stdout or (p.stderr and mode != "trace"):
        raise ValueError((program, p.returncode, p.stderr[:1200]))
    return p.stdout, p.stderr


def smoke(tmp):
    # Short and long identifiers straddle the compact-width limit. A CRLF,
    # a splice, a trigraph, a raw string and macro paste perturb coordinates.
    source = tmp / "tiny.cc"
    source.write_bytes(b"#define CAT(a,b) a ## b\r\nint CAT(abc,d) = 1+42;\r"
                       b"int name\\\nwithsplice = 5;\nint a??/\nb;\n"
                       b'auto raw = R"(x\\\ny)";\n#line 4096 "test.hpp"\n' +
                       b"".join(b"int " + b"z"*n + b";\n" for n in [1, 31, 32, 33, 128, 257]) +
                       b"int final_token;")
    results = []
    for bits, trigraphs in ((5, 0), (5, 1), (0, 0)):
        out = [run(tmp, exe, source, bits=bits, trigraphs=trigraphs) for exe in ("base", "candidate")]
        if out[0] != out[1] or b"withsplice" not in out[0][0] or b"final_token" not in out[0][0]:
            raise ValueError("Token spelling, flags, locations or warnings differ")
        results.append(dict(bits=bits, trigraphs=trigraphs, stdout=sha256(out[0][0]).hexdigest(),
                            stderr=sha256(out[0][1]).hexdigest(), summary=out[0][0].splitlines()[-1].decode()))
    return results


def fields(line):
    return {k: int(v) for k, v in (pair.split("=") for pair in line.split())}


def replay(tmp, qt, rounds, preprocessed):
    def measure(program, mode):
        stdout, _ = run(tmp, program, qt, mode=mode, preprocessed=preprocessed)
        return [fields(row) for row in stdout.decode().splitlines()]

    reference, counts = measure("count", "counts")
    if not 0 < counts["hits"] <= counts["ranges"] or not counts["lines"]:
        raise ValueError(counts)
    rows = []
    for i in range(-1, rounds):
        order = ["tokens", "lines"] if i % 2 == 0 else ["lines", "tokens"]
        sample = {"order": order}
        for mode in order:
            result = measure("base", mode)
            if mode == "tokens":
                if result[0] != reference:
                    raise ValueError("Token signature or map statistics changed")
            elif result[0]["lines"] != counts["lines"]:
                raise ValueError("Replay did not clean the expected number of lines")
            sample[mode + "_cpu_ns"] = result[-1]["cpu_ns"]
        if i >= 0:
            rows.append(sample)
    ratio = statistics.median(r["lines_cpu_ns"]/r["tokens_cpu_ns"] for r in rows)
    return dict(preprocessed=bool(preprocessed), signature=reference, counts=counts, samples=rows,
                median_paired_ratio=ratio)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path, help="trusted GCC source tree with include, libcpp and libiberty")
    p.add_argument("--qt", type=Path, help="qcustomplot.cpp expanded with g++-14 -E -P")
    p.add_argument("--rounds", type=int, default=24)
    p.add_argument("--output", type=Path)
    args = p.parse_args()
    if args.rounds < 2 or args.rounds % 2:
        p.error("Use a positive even number of rounds")
    with tempfile.TemporaryDirectory(prefix="igcc-lexer-") as directory:
        tmp = Path(directory)
        result = build(args.src.resolve(), tmp, args.qt)
        result["smoke"] = smoke(tmp)
        result["bidi"] = bidi.native(tmp)
        if args.qt:
            qt = args.qt.resolve()
            result["input"] = {"sha256": digest(qt), "bytes": qt.stat().st_size}
            result["replays"] = [replay(tmp, qt, args.rounds, flag) for flag in (0, 1)]
        report = json.dumps(result, indent=2) + "\n"
        if args.output:
            args.output.write_text(report)
        else:
            print(report, end="")
