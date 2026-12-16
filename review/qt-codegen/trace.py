#!/usr/bin/env python3
"""Locate a real Qt codegen difference in GCC's tree passes and check a small input."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "bench/github"))
from objects import invocation

GROW = "138782935b74ab226d843a5a9cd529ab66eafb5aeae4713f062f2018a28621c4"
BLOB = "4293a719d5d4efd833b08064a2a6214acd246ff87f7b0bc9e2c2baadfe43d6ae"
HB_FUNC = "hb_blob_create_from_file_or_fail"
DUMPS = ("-fdump-tree-objsz2-details", "-fdump-tree-optimized", "-fdump-rtl-expand",
         "-fdump-rtl-ira", "-fdump-rtl-reload", "-fdump-rtl-final")
MODES = ("g", "1", "2", "3", "s")


def digest(f):
    with f.open("rb") as inp:
        return file_digest(inp, "sha256").hexdigest()


def require(ok, detail):
    if not ok:
        raise ValueError(str(detail))


def tree_section(file, func):
    text = file.read_text(errors="replace")
    part = next(block for block in text.split(";; Function ")[1:]
                if block.startswith(func + " ("))
    # Keep SSA numbers, ignore addresses of the compiler's own nodes.
    return re.sub("0x[0-9a-f]{8,}", "ADDR", part)


def track(directory, name, func):
    sections = {}
    for dump in sorted(directory.glob(name + ".*.*[tr].*")):
        tag = dump.name.split(".", 2)[-1]
        if tag.endswith(("t.objsz2", "t.optimized", "r.expand")):
            data = tree_section(dump, func)
            (directory / (name + "." + tag + ".txt")).write_text(data)
            sections[tag] = sha256(data.encode()).hexdigest()
    require(len(sections) == 3, sections)
    return sections


def run(matrix, out, qt=None):
    require(digest(HERE / "grow.cc") == GROW, "changed reduced test")
    out.mkdir()
    src = out / "grow.cc"
    src.write_bytes((HERE / "grow.cc").read_bytes())
    cfile = out / "grow.c"
    cfile.write_text(src.read_text().replace("using size_type = __SIZE_TYPE__;",
                                           "typedef __SIZE_TYPE__ size_type;")
                     .replace('extern "C" ', ""))
    if qt:
        rows = json.loads((qt / "compile_commands.json").read_bytes())
        hb, = [r for r in rows if r["file"].endswith("/harfbuzz-ng/src/hb-blob.cc")]
        require(digest(Path(hb["file"])) == BLOB, "different HarfBuzz source")
        reference_obj = digest(qt / hb["output"])
    reports = {}
    for name, (pilot, path) in matrix.items():
        dest = out / name
        dest.mkdir()
        env = dict(os.environ, IGCC_CACHE="0", CCACHE_DISABLE="1", LC_ALL="C")
        env.pop("COMPILER_PATH", None)
        if path:
            env["COMPILER_PATH"] = str(path)
        cc = "/usr/bin/igcc" if pilot else "/usr/bin/gcc-14"
        cxx = "/usr/bin/ig++" if pilot else "/usr/bin/g++-14"
        result = reports[name] = {}
        for compiler, frontend, source, tag in ((cc, "cc1", cfile, "c"), (cxx, "cc1plus", src, "cpp")):
            resolved = Path(sp.check_output([compiler, "-print-prog-name=" + frontend],
                                           env=env, text=True).strip())
            if path:
                require(resolved.samefile(path / frontend), resolved)
            result[frontend] = digest(resolved)
            standard = "-std=gnu11" if tag == "c" else "-std=gnu++17"
            flags = [compiler, standard, "-frandom-seed=igcc"]
            tests = result[tag] = {}
            for level in MODES:
                mode = "-O" + level
                stem = tag + level
                args = [*flags, mode, str(source)]
                sp.run([*args, "-c", "-o", stem + ".o"], env=env, cwd=dest, check=True)
                sp.run([*args, "-DTEST_MAIN", "-o", stem], env=env, cwd=dest, check=True)
                sp.run([str(dest / stem)], env=env, cwd=dest, check=True, timeout=20)
                tests[mode] = digest(dest / (stem + ".o"))
            sp.run([*flags, "-Og", "-fdump-tree-all-details", "-fdump-rtl-expand", "-S",
                    str(source), "-o", tag + ".s"], env=env, cwd=dest, check=True)
            result[tag + "_tree"] = {p.name: digest(p) for p in sorted(dest.glob(tag + ".*.*t.*"))}
            result[tag + "_sections"] = track(dest, tag, "capacity_after")
        if qt:
            cmd = invocation(hb, qt, dest / "hb.o")
            cmd[0] = cxx
            sp.run(cmd[:1] + list(DUMPS) + cmd[1:], cwd=qt, env=env, check=True)
            sp.run(cmd[:-4] + ["-E", hb["file"], "-o", str(dest / "hb.ii")],
                   cwd=qt, env=env, check=True)
            result["preprocessed"] = digest(dest / "hb.ii")
            result["hb"] = digest(dest / "hb.o")
            result["hb_sections"] = track(dest, "hb", HB_FUNC)
            if name == "pilot":
                require(result["hb"] == reference_obj, "pilot replay does not match the Qt build")
            if name == "gcc":
                (out / "input.ii").write_bytes((dest / "hb.ii").read_bytes())
            sp.run(cmd[:-4] + ["-c", str(out / "input.ii"), "-o", str(dest / "frozen.o")],
                   cwd=qt, env=env, check=True)
            result["frozen"] = digest(dest / "frozen.o")
        print(name, result.get("hb", ""), "programs OK", flush=True)
    (out / "trace.json").write_text(json.dumps(reports, indent=2) + "\n")
    for name, result in reports.items():
        print(name, "differences from gcc")
        for lang in ("c", "cpp"):
            diff = [flag for flag, v in result[lang].items() if v != reports["gcc"][lang][flag]]
            dumps = lang + "_tree"
            first = next((k for k, v in result[dumps].items() if v != reports["gcc"][dumps].get(k)), None)
            print(lang, diff, "first tree difference", first)
        if qt:
            print("hb", [k for k in ("preprocessed", "hb", "frozen", "hb_sections")
                         if result[k] != reports["gcc"][k]])


if __name__ == "__main__":
    ap = ArgumentParser(description=__doc__)
    ap.add_argument("out", type=Path)
    ap.add_argument("--qt", type=Path)
    ap.add_argument("--control", type=Path)
    ap.add_argument("--ordered", type=Path)
    options = ap.parse_args()
    compilers = dict(gcc=(False, None), pilot=(True, None))
    for name in ("control", "ordered"):
        path = getattr(options, name)
        if path:
            compilers[name] = (False, path.resolve(strict=True))
    run(compilers, options.out.resolve(), options.qt.resolve(strict=True) if options.qt else None)
