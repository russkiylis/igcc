#!/usr/bin/env python3
"""Trace ownership of the descriptor for a generated GCC PCH on Linux."""
from argparse import ArgumentParser
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

HEADER = """#ifndef ONCE
#define ONCE
#define ACTIVE 41
#pragma push_macro("ACTIVE")
#undef ACTIVE
#define ACTIVE 7
enum { first = __COUNTER__ };
static inline int compiled(void) { return ACTIVE; }
#endif
"""
BODY = """#pragma pop_macro("ACTIVE")
enum { second = __COUNTER__ };
int main(void) {
    return !(compiled() == 7 && ACTIVE == 41 && first == 0 && second == 1);
}
"""


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def trace(root, *, language, compiler=None, installed=False):
    cxx = language == "c++"
    env = dict(PATH="/usr/bin:/bin", HOME=str(root), LC_ALL="C", IGCC_CACHE="0",
               IGCC_PIPE="0", IGCC_LD="system", SOURCE_DATE_EPOCH="1760000000")
    if compiler:
        env["COMPILER_PATH"] = str(compiler)
    driver = ("i" if installed else "") + ("g++" if cxx else "gcc")
    frontend = "cc1plus" if cxx else "cc1"

    def call(*args, success=True):
        result = subprocess.run(args, cwd=root, env=env, capture_output=True, text=True)
        if (result.returncode == 0) != success:
            raise RuntimeError(str(args[:7])+" failed: "+result.stderr[-1600:])
        return result

    if installed:
        exe = Path("/usr/libexec/igcc/14")/frontend
    else:
        exe = Path(call(driver, "-print-prog-name="+frontend).stdout.strip())
    if compiler and not exe.samefile(compiler/frontend):
        raise RuntimeError("compiler path mismatch")
    source, prepared = (("unit.cc", "unit.ii") if cxx else ("unit.c", "unit.i"))
    (root/"state.h").write_text(HEADER)
    (root/source).write_text(BODY)
    pch = root/"state.h.gch"
    call(driver, "-x", language+"-header", "state.h", "-o", pch)
    call(driver, "-E", "-fpch-preprocess", "-include", "state.h", source, "-o", prepared)
    if '#pragma GCC pch_preprocess' not in (root/prepared).read_text():
        raise RuntimeError("missing PCH marker")
    info = dict(language=language, driver=driver, frontend=sha(exe))
    for mode, args in [("include", ["-include", "state.h", source]), ("pragma", [prepared])]:
        log = root/"trace"
        call("strace", "-f", "-qq", "-yy", "-o", log, "-e", "trace=openat,close,read,lseek",
             driver, "-Werror=invalid-pch", "-c", *args, "-o", "unit.o")
        call(driver, "unit.o", "-o", "probe")
        call(root/"probe")
        lines = log.read_text(errors="replace").splitlines()
        matches = [re.match(r"^(\d+)\s+close\((\d+)<"+re.escape(str(pch))+r">\)\s+= 0$", l)
                   for l in lines if "close(" in l and str(pch) in l]
        if len(matches) != 1 or not matches[0]:
            raise RuntimeError("unexpected descriptor lifetime "+str(matches))
        pid, fd = matches[0].groups()
        proc_lines = [s for s in lines if s.split(maxsplit=1)[0] == pid]
        bad = [s for s in proc_lines if f"close({fd})" in s and "EBADF" in s]
        calls = {op: sum(f"{op}({fd}<{pch}>" in s for s in proc_lines) for op in ("read", "lseek", "close")}
        if not calls["read"] or calls["close"] != 1:
            raise RuntimeError("missing reads or unexpected close")
        if mode == "include" and bad:
            raise RuntimeError("bad close in include")
        info[mode] = dict(calls=calls, bad_closes=len(bad), object_sha256=sha(root/"unit.o"), exit=0)
    if info["include"]["object_sha256"] != info["pragma"]["object_sha256"]:
        raise RuntimeError("different output in preprocessed mode")
    return info


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--candidate", action="append", default=[], help="label=C_dir,CXX_dir")
    parser.add_argument("--installed", action="store_true")
    args = parser.parse_args()
    variants = {"stock": (None, None)}
    if args.installed:
        variants["installed"] = (None, None)
    for spec in args.candidate:
        label, paths = spec.split("=", 1)
        if label in variants:
            parser.error("duplicate candidate")
        c, cxx = paths.split(",")
        variants[label] = (Path(c).resolve(), Path(cxx).resolve())
    results = {}
    with tempfile.TemporaryDirectory(prefix="pch-igcc-") as tmp:
        for label, pair in variants.items():
            rows = results[label] = []
            for lang, directory in zip(("c", "c++"), pair):
                row = trace(Path(tmp), language=lang, compiler=directory, installed=(label=="installed"))
                rows.append(row)
                print(label, lang, {k: (row[k]["calls"], row[k]["bad_closes"])
                                    for k in ("include", "pragma")}, flush=True)
    for i in range(2):
        if len({r[i]["include"]["object_sha256"] for r in results.values()}) != 1:
            raise RuntimeError("object differs from stock in test")
    args.output.write_text(json.dumps(results, indent=2)+"\n")


if __name__ == "__main__":
    main()
