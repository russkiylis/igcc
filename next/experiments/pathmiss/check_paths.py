#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise ordinary paths, symlink spellings, absent candidates and PCH lookup."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

COUNTS = re.compile(rb"^igcc-pathmiss-counts ([0-9]+) ([0-9]+)\n", re.M)
AUDIT = re.compile(rb"^igcc-foldreuse-audit(?: [0-9]+){11}\n", re.M)
BAD = re.compile(rb"internal compiler error|segmentation fault|unrecognized command-line option|"
                 rb"please submit a full bug report|killed signal", re.I)
COMMON = ["-quiet", "-std=gnu++20", "-nostdinc", "-frandom-seed=pathmiss",
          "-fdiagnostics-color=never"]


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def diagnostics(diag, mode):
    pattern = None
    counts = None
    if mode.startswith("paired:"):
        pattern = re.compile(rb"^igcc-pathmiss-mode=" + mode[-1].encode() + rb"\n", re.M)
    elif mode == "audit":
        pattern = AUDIT
    elif mode == "counts":
        pattern = COUNTS
    if pattern:
        lines = pattern.findall(diag)
        if len(lines) != 1:
            raise ValueError(("missing or duplicate marker", mode))
        if mode == "counts":
            counts = tuple(map(int, lines[0]))
            if counts[1] > counts[0]:
                raise ValueError("more misses than probes")
        diag = pattern.sub(b"", diag)
    if re.search(rb"^igcc-(?:pathmiss|foldreuse)-", diag, re.M) or BAD.search(diag):
        raise ValueError(("unexpected diagnostic", mode, diag[:200]))
    return diag, counts


def invoke(image, mode, root, args, expected):
    env = dict(LC_ALL="C", PATH="/usr/bin:/bin", SOURCE_DATE_EPOCH="1750000000",
               TMPDIR=str(root))
    if mode.startswith("paired:"):
        env["IGCC_TEST_PATHMISS"] = mode[-1]
    p = subprocess.run([image, *COMMON, *args], cwd=root, capture_output=True, timeout=60, env=env)
    if p.stdout or p.returncode != expected:
        raise ValueError(("unexpected compiler result", mode, p.returncode, p.stderr[:320]))
    return diagnostics(p.stderr, mode)


def compile_one(image, mode, root, flags, expected, pch):
    asm, dep = root / "probe.s", root / "probe.d"
    for path in (asm, dep):
        path.unlink(missing_ok=True)
    if pch:
        # Different binaries carry different PCH checksums. Build each
        # fixture with the exact frontend that will consume it.
        header = root / "long-system-search-directory" / "only.h"
        binary = header.with_suffix(".h.gch")
        if pch == "directory":
            if binary.is_file():
                binary.unlink()
            binary.mkdir(exist_ok=True)
            binary = binary / "one"
        elif binary.is_dir():
            (binary / "one").unlink()
            binary.rmdir()
        binary.unlink(missing_ok=True)
        header.write_text("#define FROM_PCH 391\n")
        invoke(image, mode, root, [*flags, str(header), "-o", "header.s",
                                   "--output-pch", str(binary)], 0)
        if not binary.stat().st_size:
            raise ValueError("empty precompiled header")
        header.unlink()
    args = [*flags, "-H", "-MD", dep.name, "-MT", "probe.o", "probe.cc", "-o", asm.name]
    diag, count = invoke(image, mode, root, args, expected)
    if ((expected and not diag) or (not expected and (not asm.stat().st_size or not dep.stat().st_size))
            or (pch and not re.search(rb"^! .*only[.]h[.]gch", diag, re.M))):
        raise ValueError(("incomplete compiler output", mode, diag[:240]))
    return (expected, digest(asm) if asm.exists() else None, digest(dep) if dep.exists() else None,
            sha256(diag).hexdigest()), count


def fixtures(root):
    s, t = root / "s", root / "t"
    main = root / "long-system-search-directory"
    other = root / "fallback"
    for directory in (main, other, s, t):
        directory.mkdir()
    (s / "body.h").write_text('#include "side.h"\n')
    (t / "body.h").hardlink_to(s / "body.h")
    for where, value in ((main, 93), (s, 14), (t, 42)):
        (where / "side.h").write_text(f"#define VALUE {value}\n")
    alias = main / "alias.h"
    alias.symlink_to("../s/body.h")
    paths = ["-isystem", str(main), "-isystem", str(other)]
    for key, expected, flags in (("shorter", 14, paths),
                                 ("uncanonical", 93, [*paths, "-fno-canonical-system-headers"]),
                                 ("user", 93, ["-I", str(main)])):
        yield key, f"#include <alias.h>\nstatic_assert (VALUE == {expected});\n", flags, 0, None
    alias.unlink()
    alias.symlink_to("../t/body.h")
    yield "same-inode", "#include <alias.h>\nstatic_assert (VALUE == 42);\n", paths, 0, None
    (main / "z.h").symlink_to("../header-name-that-is-longer-than-the-full-alias-name.h")
    (root / "header-name-that-is-longer-than-the-full-alias-name.h").write_text('#include "side.h"\n')
    (root / "side.h").write_text("#define VALUE 112\n")
    yield "longer", "#include <z.h>\nstatic_assert (VALUE == 93);\n", paths, 0, None
    (main / "dir").symlink_to("../s")
    (main / "dangling.h").symlink_to("../s/absent.h")
    (main / "loop.h").symlink_to("loop.h")
    (main / "not-dir").write_text("unused\n")
    (main / "folder.h").mkdir()
    for key in ("fallback.h", "dangling.h", "folder.h", "dir/absent.h", "not-dir/body.h"):
        target = other / key
        target.parent.mkdir(exist_ok=True)
        target.write_text("#define OK 7\n")
        yield key, f"#include <{key}>\nstatic_assert (OK == 7);\n", paths, 0, None
    (main / "include-next.h").write_text("#include_next <include-next.h>\n")
    (other / "include-next.h").write_text("#define NEXT 73\n")
    yield "next", "#include <include-next.h>\nstatic_assert (NEXT == 73);\n", paths, 0, None
    yield "unresolved", ("#if __has_include (<absent.h>) || __has_include (<dir/no.h>)\n"
                         "#error unexpected\n#endif\n"), paths, 0, None
    yield "missing", "#include <absent.h>\n", paths, 1, None
    yield "cycle", "#include <loop.h>\n", paths, 1, None
    if os.geteuid() != 0:
        unreadable = main / "read.h"
        unreadable.write_text("#define FAIL 1\n")
        unreadable.chmod(0)
        if not os.access(unreadable, os.R_OK):
            yield "denied", "#include <read.h>\n", paths, 1, None
    for pch in ("file", "directory"):
        yield "pch-" + pch, ("#include <only.h>\nstatic_assert (FROM_PCH == 391);\n"), paths, 0, pch


def check(images):
    images = {k: v.resolve(strict=True) for k, v in images.items() if v}
    if ("base" in images) != ("lean" in images) or not ({"base", "paired"} & images.keys()):
        raise ValueError("need a base and lean pair or --paired")
    before = {k: digest(v) for k, v in images.items()}
    if len(set(before.values())) != len(images):
        raise ValueError("need distinct frontend binaries")
    runs = [(k, v) for k, v in images.items() if k != "paired"]
    if "paired" in images:
        runs.extend((mode, images["paired"]) for mode in ("paired:0", "paired:1"))
    results = {}
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        for key, body, flags, expect, pch in fixtures(root):
            (root / "probe.cc").write_text(body)
            products, counts = [], None
            for mode, image in runs:
                try:
                    product, counter = compile_one(image, mode, root, flags, expect, pch)
                except Exception as error:
                    raise ValueError((key, mode, str(error))) from error
                products.append(product)
                if counter is not None:
                    counts = counter
            if len(set(products)) != 1:
                raise ValueError((key, products))
            if counts is not None:
                if key in ("uncanonical", "user") and counts != (0, 0):
                    raise ValueError(("ordinary spelling was probed", key, counts))
                if key in ("unresolved", "missing", "fallback.h", "dangling.h", "pch-file") and not counts[1]:
                    raise ValueError(("fixture did not exercise an absent path", key))
            results[key] = dict(product=products[0], counts=counts)
    if before != {mode: digest(image) for mode, image in images.items()}:
        raise ValueError("compiler changed during tests")
    return dict(images=before, rows=results)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    for mode in ("base", "lean"):
        cli.add_argument(mode, nargs="?", type=Path)
    for mode in ("audit", "counts", "paired"):
        cli.add_argument("--" + mode, type=Path)
    args = cli.parse_args()
    if bool(args.base) != bool(args.lean) or not (args.base or args.paired):
        cli.error("pass a base and lean image or --paired")
    print(json.dumps(check(vars(args)), sort_keys=True))
