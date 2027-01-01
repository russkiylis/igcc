#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check raw cc1plus products and the internal table cross-checks without timing."""
from argparse import ArgumentParser
from base64 import b64decode
import gzip
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "qtscreen"))
import run as qt

NAMES = ("gets", "hits", "spilled_gets", "puts", "spilled_puts", "resets",
         "walks", "nested", "visits", "duplicates", "spilled_visits")
MARK = re.compile(rb"^igcc-foldreuse-audit((?: [0-9]+){11})\n", re.M)


ICE = re.compile(rb"internal compiler error|Segmentation fault|No such file or directory|Killed signal|"
                 rb"unrecognized command-line option|please submit a full bug report", re.I)
CORPUS_BYTES = 286102
CORPUS = "0de35324a34ed0375fe6ffb1db2c9425d2dc089b13fcc37dade90ef90afcf9ac"


def corpus(gcc, cases):
    if cases:
        with gzip.open(cases, "rb") as stream:
            raw = stream.read(CORPUS_BYTES + 1)
    else:
        from freeze import encode
        raw = encode(gcc)
    if len(raw) != CORPUS_BYTES or sha256(raw).hexdigest() != CORPUS:
        raise ValueError("expected the pinned 228 GNU and local probes")
    return {name: (b64decode(body, validate=True), flags)
            for name, (body, flags) in json.loads(raw).items()}


def stress(tests):
    # Keep these off the timing path. A low expansion threshold requests
    # frequent GGC collections, including between separate functions.
    extra = ["--param=ggc-min-expand=0", "--param=ggc-min-heapsize=0", "-fchecking=1"]
    result = {}
    for name in ("igcc/many.C", "igcc/trees.C", "igcc/spill.C", "igcc/private.C"):
        body, flags = tests[name]
        result[name] = (body, [*flags, *extra])
    body = b"""
template<class T> T adjust(T x) { return (x < 0 ? -x : x) + 5; }
int f(int x) { return adjust(x) - adjust(1); }
"""
    for year, addition in (
        ("98", b""),
        ("03", b""),
        ("11", b"constexpr int sq(int x) { return x*x; } static_assert(sq(4)==16, \"sq\");"),
        ("14", b"constexpr int inc(int x) { return ++x; } static_assert(inc(2)==3, \"inc\");"),
        ("17", b"template<class... T> constexpr int sum(T... t) { return (t + ...); }"
               b"static_assert(sum(1,2,3)==6);"),
        ("20", b"consteval int immediate(int n) { return n+1; } int g(){ return immediate(7); }"),
        ("23", b"constexpr int h(int x) { if consteval {return immediate(x);} else {return x;} }"
               b"static_assert(h(9)==10); int r(int x){return h(x);}"),
        ("26", b"template<class... T> constexpr auto pick(T... p) {return p...[1];}"
               b"static_assert(pick(2,5)==5);"),
    ):
        body += addition + b"\n"
        for dialect in ("c++", "gnu++"):
            name = dialect + year
            result[name] = (body, ["-std=" + name, "-pedantic-errors", "-O1", "-g0", *extra])
    return result


def compile_one(image, flags, src, work, check):
    asm, dep = work / "probe.s", work / "probe.d"
    for path in (asm, dep):
        path.unlink(missing_ok=True)
    env = dict(PATH="/usr/bin:/bin", LC_ALL="C", SOURCE_DATE_EPOCH="1750000000",
               TMPDIR=str(work))
    cmd = [image, *flags, "-MD", dep.name, "-MT", "probe.o", src, "-o", asm.name]
    child = subprocess.run(cmd, cwd=work, env=env, capture_output=True, timeout=180)
    diag = child.stderr
    counts = Counter()
    if check:
        matches = MARK.findall(diag)
        if len(matches) != 1 or diag.count(b"igcc-foldreuse-audit") != 1:
            raise ValueError(("missing audit record", src.name, child.returncode, diag[:240]))
        counts.update(dict(zip(NAMES, map(int, matches[0].split()), strict=True)))
        diag = MARK.sub(b"", diag)
    if (child.returncode not in (0, 1) or child.stdout or ICE.search(diag)
            or not dep.is_file() or not dep.stat().st_size
            or (child.returncode == 0 and (not asm.is_file() or not asm.stat().st_size))
            or (child.returncode and not diag)):
        raise ValueError(("unexpected compiler outcome", src.name, child.returncode, diag[:240]))
    return (child.returncode, qt.cc.digest(asm) if asm.is_file() else None,
            qt.cc.digest(dep), sha256(diag).hexdigest()), counts


def compare(images, flags, src, work):
    runs = [compile_one(image, flags, src, work, i == 2) for i, image in enumerate(images)]
    products = [r[0] for r in runs]
    control = products[0]
    if any(p[:3] != control[:3] for p in products):
        raise ValueError(("different status, assembly or dependencies",
                          [p[:3] for p in products]))
    observed = {control[3]}
    diagnostics = {p[3] for p in products}
    if len(diagnostics) > 1:
        # Some consteval errors have multiple complete diagnostic orders.
        # Keep the hashes and require exact control transcripts for each.
        for _ in range(32):
            extra = compile_one(images[0], flags, src, work, False)[0]
            if extra[:3] != control[:3]:
                raise ValueError(("unstable control", src.name))
            observed.add(extra[3])
        if not diagnostics <= observed:
            raise ValueError(("diagnostic difference", src.name))
    return dict(status=control[0], asm=control[1], dep=control[2],
                diagnostics=[p[3] for p in products], observed=sorted(observed),
                counts=dict(runs[-1][1]))


def audit(images, flags, work, cases, fixture):
    results, counts, stats = {}, Counter(), Counter()
    for name, item in cases.items():
        if fixture:
            src, opts = item, flags
            if qt.cc.digest(src) != qt.MANIFEST["hashes"][qt.CASES[name]]:
                raise ValueError(("changed Qt source", name))
        else:
            src = Path("case.cc")
            body, settings = item
            (work / src).write_bytes(body)
            opts = [*flags, *settings]
        try:
            result = compare(images, opts, src, work)
        except (ValueError, subprocess.TimeoutExpired) as error:
            raise ValueError(("audit failed on input", name, str(error))) from error
        if not fixture:
            result["flags"] = settings
        if fixture and result["status"]:
            raise ValueError(("Qt input did not compile", name))
        result["source"] = qt.cc.digest(work / src)
        results[name] = result
        counts.update(result["counts"])
        stats["rejected" if result["status"] else "compiled"] += 1
        stats["exact" if len(set(result["diagnostics"])) == 1 else "variant"] += 1
    return dict(results=results, counts=dict(counts), stats=dict(stats))


def main():
    cli = ArgumentParser(description=__doc__)
    for field in ("control", "lean", "audit", "output"):
        cli.add_argument(field, type=Path)
    inputs = cli.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--gcc", type=Path, help="extracted GNU 16.2 source root")
    inputs.add_argument("--cases", type=Path, help="private archive from freeze.py")
    cli.add_argument("--stress", action="store_true", help="include 20 extra dialect and GGC checks")
    cli.add_argument("--source", type=Path, required=True, help="QmlPuppetCommunication tree")
    cli.add_argument("--sysroot", type=Path, default=Path("/"))
    cli.add_argument("--private", type=Path)
    args = cli.parse_args()
    images = [p.resolve(strict=True) for p in (args.control, args.lean, args.audit)]
    fingerprints = [qt.cc.digest(p) for p in images]
    if len(set(fingerprints)) != 3 or args.output.exists():
        cli.error("need three different images and a new result file")
    src = args.source.resolve()
    opts = qt.cc.options(args.sysroot.resolve(), src, args.private.resolve() if args.private else None)
    common = [a for a in opts if not a.startswith(("-std=", "-O", "-g", "-I", "-DQT", "-Wno-attributes"))]
    with TemporaryDirectory() as temp:
        work = Path(temp)
        tests = corpus(args.gcc, args.cases)
        gnu = audit(images, common, work, tests, False)
        suites = {"gnu": gnu}
        if args.stress:
            extra = audit(images, common, work, stress(tests), False)
            if extra["stats"].get("rejected"):
                raise ValueError("unexpected GGC/dialect rejection")
            suites["stress"] = extra
        suites["qt"] = audit(images, opts, work, {n: src / p for n, p in qt.CASES.items()}, True)
    if fingerprints != [qt.cc.digest(p) for p in images]:
        raise ValueError("compiler changed during audit")
    with args.output.open("x") as out:
        json.dump(dict(images=fingerprints, **suites), out, indent=2)
        out.write("\n")
    for suite in suites.values():
        print(suite["stats"], suite["counts"])


if __name__ == "__main__":
    main()
