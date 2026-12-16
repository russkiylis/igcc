#!/usr/bin/env python3
"""Test source display on long lines through a real compiler, using the LF form as an oracle."""
from argparse import ArgumentParser
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

BASE = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "IGCC_CACHE": "0", "CCACHE_DISABLE": "1",
        "SOURCE_DATE_EPOCH": "1760000000"}
ENDINGS = {"lf": b"\n", "none": b"", "cr": b"\r", "crlf": b"\r\n"}
TEXT = b"int measured = ; // newline behavior "
NAME = {"c": "sample.c", "c++": "sample.cc"}
PROGRAM = {"c": "cc1", "c++": "cc1plus"}
FORMATS = {"plain": [], "wrapped": ["-fmessage-length=80"], "json": ["-fdiagnostics-format=json"],
           "utf8": ["-finput-charset=UTF-8"], "latin1": ["-finput-charset=ISO-8859-1"]}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def layouts(count):
    for n in (4096, 8192, 65536, 131072, 262144, 524288, 1048576):
        for delta in [-1, 0, 1]:
            yield ("plain", n+delta, b"", count if delta != 1 else 1)
    for n in (4096, 1048576):
        for fmt in ("wrapped", "json", "utf8", "latin1"):
            yield (fmt, n, b"", count)
        for before in (b"\xef\xbb\xbf", b"int ok;\n", b"int ok;\r\n", b"int ok;\r"):
            yield ("plain", n-len(before), before, count)


def compilers(label, top, lang):
    env = BASE.copy()
    driver = "/usr/bin/" + ("gcc" if lang == "c" else "g++")
    if label == "installed":
        driver = "/usr/bin/" + ("igcc" if lang == "c" else "ig++")
    elif label != "debian":
        folder = top/"frontends"/label
        env["COMPILER_PATH"] = str(folder)
    exe = PROGRAM[lang]
    path = Path(subprocess.check_output([driver, "-print-prog-name="+exe], env=env, text=True).strip())
    if label not in ("installed", "debian") and not path.samefile(folder/exe):
        raise ValueError("unresolved compiler for "+label)
    return driver, env, digest(path.read_bytes())


def run_one(cc, temp, lang, fmt, name):
    driver, env, _ = cc
    cmd = [driver, "-fdiagnostics-color=never", "-fsyntax-only", *FORMATS[fmt], name]
    res = subprocess.run(cmd, env=env, cwd=temp, capture_output=True, timeout=60)
    data = res.stderr
    if res.stdout:
        raise ValueError("Unexpected stdout")
    return dict(code=res.returncode, bytes=len(data), stderr=digest(data),
                shown=TEXT in data, error=b"error:" in data or b'"kind": "error"' in data,
                confused=b"confused by earlier errors" in data,
                ice=b"internal compiler error" in data)


def run(opts, directory):
    comp = {tag: compilers(tag, opts.top.resolve(), opts.lang) for tag in ("debian", *opts.compare)}
    info = {tag: {"driver": c[0], "frontend": c[2]} for tag, c in comp.items()}
    report = dict(compilers=info, language=opts.lang, repeats=opts.repeat, cases=[])
    counts = {tag: Counter() for tag in comp}
    name = NAME[opts.lang]
    for fmt, size, before, repeat in layouts(opts.repeat):
        line = before + TEXT.ljust(size, b"x")
        file = directory/name
        file.write_bytes(line+b"\n")
        oracle = run_one(comp["debian"], directory, opts.lang, fmt, name)
        if (not oracle["error"] or not (oracle["shown"] or fmt == "json")
                or oracle["code"] != 1 or oracle["ice"] or oracle["confused"]):
            raise ValueError(f"Invalid LF control: {fmt}, {size}, {before}, {oracle}")
        row = dict(format=fmt, size=size, before=before.hex(), oracle=oracle, trials=[])
        for ending, delim in ENDINGS.items():
            file.write_bytes(line+delim)
            for step in range(repeat if ending in ("none", "cr") else 1):
                results = {}
                for tag, cc in comp.items():
                    result = run_one(cc, directory, opts.lang, fmt, name)
                    if result != oracle:
                        results[tag] = result
                    counts[tag]["changed" if result != oracle else "match"] += 1
                    counts[tag]["confused"] += result["confused"]
                    counts[tag]["ice"] += result["ice"]
                row["trials"].append(dict(ending=ending, step=step, differences=results))
        report["cases"].append(row)
        if size == 1048576 or any(v["differences"] for v in row["trials"]):
            print(fmt, size, before.hex(), {k: c["changed"] for k, c in counts.items()}, flush=True)
    report["counts"] = counts
    opts.output.write_text(json.dumps(report, indent=2) + "\n")
    print(counts)
    for k in opts.require or []:
        if k not in comp or counts[k]["changed"]:
            raise ValueError("Unexpected diagnostics for "+k)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("top", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--compare", action="append", default=[])
    p.add_argument("--require", action="append")
    p.add_argument("--lang", choices=NAME, default="c++")
    p.add_argument("--repeat", type=int, default=3)
    opts = p.parse_args()
    if opts.repeat < 1 or len(set(opts.compare+["debian"])) != len(opts.compare)+1:
        p.error("unique labels and a positive repetition count required")
    with tempfile.TemporaryDirectory(prefix="igcc-lines-") as temp:
        run(opts, Path(temp))
