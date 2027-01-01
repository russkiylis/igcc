#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Test the exact slot and clear fragments without a GCC build or user input."""
from argparse import ArgumentParser
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
spec = spec_from_file_location("allocator_recipe", HERE / "generate.py")
generator = module_from_spec(spec)
spec.loader.exec_module(generator)


def variants():
    out = []
    for name, stats, debug, flag in (
            ("normal", 0, 0, None), ("debug2", 0, 2, None), ("debug3", 0, 3, None),
            ("stats", 1, 0, None), ("poisoned", 0, 0, "ENABLE_GC_CHECKING"),
            ("always_collect", 0, 0, "ENABLE_GC_ALWAYS_COLLECT"),
            ("annotations", 0, 0, "ENABLE_VALGRIND_ANNOTATIONS"),
            ("checking", 0, 0, "ENABLE_VALGRIND_CHECKING")):
        values = dict(igcc_try_alloc=name, GATHER_STATISTICS=stats, GGC_DEBUG_LEVEL=debug)
        if flag:
            values[flag] = 1
        out.extend(f"#define {key} {value}" for key, value in values.items())
        out.append('#include "slot.inc"')
        out.extend(f"#undef {key}" for key in values)
    for key, code in (("plain", generator.DEFAULT), ("exact", generator.EXACT),
                      ("grouped", generator.GROUPED)):
        out.append(f"static void clear_{key} (void *buf, size_t size)\n{{\n{code}\n}}")
    return "\n".join(out) + "\n"


def main(args):
    with TemporaryDirectory() as tmp:
        directory = Path(tmp)
        (directory / "variants.inc").write_text(variants())
        command = [args.cxx, "-std=c++14", "-O2", "-Wall", "-Wextra", "-Werror",
                   "-I", str(directory), "-I", str(HERE)]
        if args.sanitize:
            command += ["-fsanitize=address,undefined", "-fno-sanitize-recover=all"]
        exe = directory / "model"
        subprocess.run([*command, HERE / "model.cc", "-o", exe], cwd=directory, check=True)
        subprocess.run([exe], cwd=directory, check=True)
    if args.root:
        for mode in generator.MODES:
            units = generator.render(args.root.resolve(strict=True), mode)
            for name, text in units.items():
                if mode == "base":
                    src = args.root / "gcc" / (name + ".cc")
                    if text.partition("\n")[2].encode() != src.read_bytes():
                        raise ValueError("changed base source")
            if mode != "base":
                page = units["ggc-page"]
                for code in ("G.allocated += amount;", "timevar_ggc_mem_total += amount;",
                             "igcc_alloc_fallback", "igcc_try_alloc"):
                    if code not in page:
                        raise ValueError("missing allocator step")
        print("generated", len(generator.MODES), "pairs")


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, help="exp2 patched GCC tree")
    cli.add_argument("--cxx", default="c++")
    cli.add_argument("--sanitize", action="store_true")
    main(cli.parse_args())
