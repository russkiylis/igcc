#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Can the existing lab2 engine resume the same file while GCC emits debug information?"""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

from focus import Branch, ENGINE, HERE, Job, SingleFile, boundary, digest, need
from driver import ENV, compiler

DEFAULT = Path("/usr/bin/ig++")
CASES = (
    ("-O0", "-g0"),
    ("-O0", "-g"),
    ("-O0", "-g1"),
    ("-O0", "-g2"),
    ("-O0", "-g3"),
    ("-O0", "-g", "-gdwarf-4"),
    ("-O0", "-g3", "-gdwarf-4"),
    ("-O0", "-ggdb"),
    ("-O0", "-gdwarf-5"),
    ("-O0", "-g1", "-g0"),
    ("-Og", "-g"),
    ("-O2", "-g"),
    ("-O3", "-g0"),
)
HEADER = b"""#pragma once
#define SLOT(n) ((n)+__COUNTER__)
constexpr int first = SLOT(4);
template <typename T> T entry(T value) { return value + first; }
"""
PREFIX = b"""#include "numbers.h"
#include <array>
#include <cstdio>
#include <string_view>
"""


def source(n):
    return (PREFIX + b"\n"*n + b"""#define SHOW(v) (v)
constexpr std::string_view label = __FILE__;
int value(int base) {
    std::array<int, 3> values{entry(base), SLOT(0), __LINE__};
    return values[0] + values[1];
}
int main() {
    std::printf("%d %s\\n", SHOW(value("""+str(n).encode()+b""")), label.data());
}
""")


def sections(body):
    # These fixtures use ELF64 little endian and ordinary section numbering.
    # All fields are used only on fresh objects built by this test.
    need(body[:6] == b"\x7fELF\x02\x01" and struct.unpack_from("<H", body, 18)[0] == 62, "ELF64 amd64")
    start, = struct.unpack_from("<Q", body, 40)
    size, count, names = struct.unpack_from("<3H", body, 58)
    need(size == 64 and 0 < names < count and start+size*count <= len(body), "section directory")
    records = [struct.unpack_from("<IIQQQQIIQQ", body, start+size*i) for i in range(count)]
    offset, length = records[names][4:6]
    table = body[offset:offset+length]
    result = {}
    for index, kind, _, _, first, extent, *_ in records:
        if not index or kind == 8:  # SHT_NOBITS
            continue
        need(index < len(table) and first+extent <= len(body), "section bounds")
        name = table[index:table.index(b"\0", index)].decode()
        result.setdefault(name, []).append(digest(body[first:first+extent]))
    return result


def run_app(folder, path, value):
    binary = folder/"test"
    subprocess.run([DEFAULT, path, "-o", binary, "-fuse-ld=mold"], check=True,
                   stdin=subprocess.DEVNULL, cwd=folder, env=ENV, timeout=30)
    text = subprocess.check_output([binary], cwd=folder, env=ENV, timeout=10)
    need(text == f"{value+5} {folder}/main.cpp\n".encode(), "stale program")
    return digest(binary.read_bytes())


def metadata(folder, job, result, n):
    need(result.status == 0 and not result.diagnostics and result.obj and result.deps, "expected a quiet compile")
    need(b"numbers.h" in result.deps and b".gch" not in result.deps, "dependencies")
    return dict(obj=digest(result.obj), deps=digest(result.deps), size=len(result.obj),
                sections=sections(result.obj), executable=run_app(folder, job.obj, n))


def run(folder):
    (folder/"numbers.h").write_bytes(HEADER)
    engine = ENGINE/"cxx"
    doc = dict(format=1, engine=compiler(engine), reference=compiler(DEFAULT),
               script=digest(Path(__file__).read_bytes()), header=digest(HEADER),
               sources=[digest(source(n)) for n in range(3)], cases=[])
    doc["policy"] = digest((HERE/"focus.py").read_bytes())
    for flags in CASES:
        test = dict(flags=flags, steps=[])
        job = Job(folder, folder/"main.cpp", folder, ["-std=c++20", *flags], boundary(source(0)))
        job.write(source(0))
        if flags == ("-O0", "-g", "-gdwarf-4"):
            # A measured negative control. The old split assembly step did
            # not forward the request for DWARF 4. Preserve it only in this test.
            with Branch(job, engine) as old:
                test["unfixed"] = []
                for n in range(3):
                    if n:
                        job.write(source(n))
                    test["unfixed"].append(metadata(folder, job, old.compile(), n))
            job.write(source(0))
        with SingleFile(job, engine) as parent:
            need(not parent.prefix_diagnostics, "prefix diagnostic")
            test["setup_ns"] = parent.setup_ns
            for n in range(3):
                if n:
                    job.write(source(n))
                # Direct output is written only after consuming the trial.
                result = parent.compile()
                fast = metadata(folder, job, result, n)
                expected = job.direct(DEFAULT)
                plain = metadata(folder, job, expected, n)
                test["steps"].append(dict(fast=fast, plain=plain, trial_ns=result.elapsed, direct_ns=expected.elapsed))
        doc["cases"].append(test)
        print(" ".join(flags), "identical", sum(s["fast"] == s["plain"] for s in test["steps"]), "/ 3", flush=True)
    return doc


def verify(doc):
    info = json.loads((HERE.parents[1]/"launch/results/identity.json").read_text())
    need(doc["format"] == 1 and doc["engine"] == dict(cc1plus=info["cc1plus"], target="x86_64-linux-gnu")
         and doc["reference"] == dict(cc1plus=info["reference"], target="x86_64-linux-gnu")
         and doc["script"] == digest(Path(__file__).read_bytes())
         and doc["policy"] == digest((HERE/"focus.py").read_bytes()), "version")
    need(doc["header"] == digest(HEADER) and doc["sources"] == [digest(source(n)) for n in range(3)]
         and [tuple(c["flags"]) for c in doc["cases"]] == list(CASES), "inputs")
    identical = 0
    for case in doc["cases"]:
        steps = case["steps"]
        need(case["setup_ns"] > 0 and len(steps) == 3 and len({s["plain"]["obj"] for s in steps}) == 3,
             "missing source change")
        if tuple(case["flags"]) == ("-O0", "-g", "-gdwarf-4"):
            need(len(case["unfixed"]) == 3, "negative controls")
            for old, s in zip(case["unfixed"], steps):
                plain = s["plain"]
                keys = old["sections"].keys() | plain["sections"].keys()
                changes = {k for k in keys if old["sections"].get(k) != plain["sections"].get(k)}
                need(old["deps"] == plain["deps"] and old["obj"] != plain["obj"]
                     and changes == {".debug_line", ".rela.debug_line"}, "DWARF 4 control")
        for step in steps:
            expected, fast = step["plain"], step["fast"]
            for result in (fast, expected):
                present = result["sections"]
                debug = "-g0" not in case["flags"]
                need(".text" in present and (".debug_line" in present) == debug
                     and (".debug_info" in present) == debug and (".debug_macro" in present) ==
                     ("-g3" in case["flags"]), "debug sections")
                need(result["size"] > 0 and all(len(result[k]) == 64 for k in ("obj", "deps", "executable")),
                     "product hash")
            if fast == expected:
                identical += 1
            else:
                keys = fast["sections"].keys() | expected["sections"].keys()
                print(case["flags"], sorted(k for k in keys if fast["sections"].get(k) != expected["sections"].get(k)))
    print(identical, "/", 3*len(CASES), "identical objects, dependencies, sections and executables")
    return identical


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--run", type=Path)
    args = cli.parse_args()
    if args.run:
        with TemporaryDirectory() as scratch:
            report = run(Path(scratch).resolve())
        with args.run.open("xb") as out:
            out.write(gzip.compress((json.dumps(report, sort_keys=True)+"\n").encode(), mtime=0))
        verify(report)
    else:
        count = verify(json.loads(gzip.decompress((HERE/"results/debug.json.gz").read_bytes())))
        need(count == 3*len(CASES), "debug regression")
