#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare real C++ frontends and verify local and promoted visited sets."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
FOLD = re.compile(rb"^igcc-foldreuse-audit((?: [0-9]+){11})\n", re.M)
COUNTS = re.compile(rb"^igcc-shortwalk-counts((?: [0-9]+){10})\n", re.M)
BAD = re.compile(rb"internal compiler error|Segmentation fault|No such file or directory|Killed signal|"
                 rb"unrecognized command-line option|please submit a full bug report", re.I)
NAMES = ("slots_bytes", "storage_bytes", "roots", "visits", "duplicates", "promoted",
         "packs", "pack_visits", "pack_duplicates", "pack_promoted")
REJECT = {5, 6, 7, 11}
MODES = ("base", "lean", "paired:0", "paired:1", "audit", "counts")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read_counts(raw):
    row = dict(zip(NAMES, map(int, raw.split()), strict=True))
    if any(v < 0 for v in row.values()):
        raise ValueError("negative counter")
    if not row["roots"] and not row["packs"]:
        if any(row.values()):
            raise ValueError("unexpected visit without a walk")
        return row
    if row["slots_bytes"] != 128 or not 0 < row["storage_bytes"] <= 512:
        raise ValueError("unexpected visited-set size")
    for prefix, walks in (("", "roots"), ("pack_", "packs")):
        if (row[prefix + "promoted"] > row[walks]
                or row[prefix + "duplicates"] > row[prefix + "visits"]
                or row[prefix + "promoted"] * 5 > row[prefix + "visits"] - row[prefix + "duplicates"]):
            raise ValueError("inconsistent walker counters")
    return row


def strip_mark(diag, pattern):
    markers = pattern.findall(diag)
    if len(markers) != 1:
        raise ValueError(("unexpected number of instrumentation lines", len(markers), diag[:180]))
    return pattern.sub(b"", diag), markers[0]


def compile_one(image, mode, flags, work):
    asm, dep = work / "probe.s", work / "probe.d"
    for file in (asm, dep):
        file.unlink(missing_ok=True)
    env = dict(PATH="/usr/bin:/bin", LC_ALL="C", SOURCE_DATE_EPOCH="1750000000",
               TMPDIR=str(work))
    if mode.startswith("paired:"):
        env["IGCC_TEST_SHORTWALK"] = mode[-1]
    cmd = [image, "-quiet", "-nostdinc", "-frandom-seed=shortwalk",
           "-fdiagnostics-color=never", *flags, "-MD", dep.name, "-MT", "probe.o",
           "cases.cc", "-o", asm.name]
    child = subprocess.run(cmd, cwd=work, env=env, capture_output=True, timeout=120)
    diag = child.stderr
    counts = {}
    if mode.startswith("paired:"):
        diag, _ = strip_mark(diag, re.compile(rb"^igcc-shortwalk-mode=" + mode[-1].encode() + rb"\n", re.M))
    elif mode == "audit":
        diag, _ = strip_mark(diag, FOLD)
    elif mode == "counts":
        diag, line = strip_mark(diag, COUNTS)
        counts = read_counts(line)
    if (child.returncode not in (0, 1) or child.stdout or BAD.search(diag)
            or b"igcc-shortwalk" in diag or b"igcc-foldreuse" in diag
            or not dep.is_file() or not dep.stat().st_size
            or (not child.returncode and (not asm.is_file() or not asm.stat().st_size))
            or (child.returncode and not diag)):
        raise ValueError(("unexpected frontend output", mode, child.returncode, diag[:180]))
    return (child.returncode, digest(asm) if asm.is_file() else None,
            digest(dep), sha256(diag).hexdigest()), counts


def plans(quick):
    yield "smoke98", (0,), ["-std=gnu++98", "-O0"]
    if not quick:
        yield "smoke03", (0,), ["-std=c++03", "-O0"]
    standard = tuple(i for i in range(1, 15) if i not in (8, 9, 10))
    for year in ((20, 26) if quick else (11, 14, 17, 20, 23, 26)):
        cases = list(standard)
        cases.extend(i for y, i in ((17, 8), (20, 9), (26, 10)) if year >= y)
        if quick:
            cases = [1, 6, 14] if year == 20 else [10]
        yield "gnu" + str(year), cases, [f"-std=gnu++{year}", "-O1"]
    if not quick:
        for group, flags in (
            ("strict", ["-std=c++20", "-O2", "-pedantic-errors"]),
            ("debug", ["-std=gnu++20", "-O0", "-g"]),
            ("checking", ["-std=gnu++20", "-O1", "-fchecking=2"]),
            ("gc", ["-std=gnu++20", "-O0", "--param=ggc-min-expand=0", "--param=ggc-min-heapsize=0"]),
            ("openmp", ["-std=gnu++20", "-O1", "-fopenmp"]),
            ("modules", ["-std=gnu++20", "-O1", "-fmodules"]),
        ):
            yield group, (*standard, 8, 9), flags


def large():
    params = ", ".join(str(i) for i in range(128))
    addends = " + ".join(f"x * {n}" for n in range(1, 129))
    # Put the expression inside a template so the bare-pack check sees
    # distinct tree nodes before instantiation, then exercise the output.
    return (f"template<class T> int sum (T x) {{ return expand ({params}) + ({addends}); }}\n"
            "int probe (int x) { return sum (x); }\n").encode()


def check(images, quick=False):
    images = [p.resolve(strict=True) for p in images]
    signatures = [digest(p) for p in images]
    if len(set(signatures)) != 5:
        raise ValueError("need distinct base, lean, paired, audit and counts executables")
    runs = [images[0], images[1], images[2], images[2], images[3], images[4]]
    rows = {}
    total = Counter()
    with TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        (work / "cases.cc").write_bytes((HERE / "cases.cc").read_bytes())
        (work / "large.inc").write_bytes(large())
        for group, cases, options in plans(quick):
            for case in cases:
                flags = [*options, "-DWALK_CASE=" + str(case)]
                products = []
                try:
                    for mode, image in zip(MODES, runs, strict=True):
                        product, counts = compile_one(image, mode, flags, work)
                        products.append(product)
                    if products[0][0] != int(case in REJECT) or len(set(products)) != 1:
                        raise ValueError(("exit status, assembly, dependencies or diagnostics", products))
                except Exception as error:
                    raise ValueError((group, case, str(error))) from error
                total.update({k: v for k, v in counts.items() if not k.endswith("_bytes")})
                rows[group + "-" + str(case)] = dict(result=products[0], counts=counts)
    if signatures != [digest(p) for p in images]:
        raise ValueError("compiler changed during checks")
    if not all(total[name] for name in ("visits", "duplicates", "promoted", "pack_visits", "pack_promoted")):
        raise ValueError(("missing promotion, pack or duplicate coverage", total))
    return dict(images=signatures, cases=digest(HERE / "cases.cc"),
                generated=sha256(large()).hexdigest(), total=total, rows=rows)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("images", type=Path, nargs=5, metavar="IMAGE")
    cli.add_argument("--quick", action="store_true")
    args = cli.parse_args()
    print(json.dumps(check(args.images, args.quick), sort_keys=True))
