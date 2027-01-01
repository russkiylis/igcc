#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise unchanged calls, clobbers, fallback cases and different x86 ABIs."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os

from large import FIELDS, digest, need, sample

SOURCE = Path(__file__).with_name("calls.cc")
COMMON = ("-quiet", "-nostdinc", "-fPIC", "-fpreprocessed", "-fdiagnostics-color=never",
          "-frandom-seed=callprefix")
EXTRA = {
    "plain": "",
    "exception": """long recover (long x) {
  try { return combine (x, x); }
  catch (int y) { return combine (x, y); }
}
""",
    "target": """__attribute__((target("avx2"))) long fast (long x) {
  return unix_style (x, x) + combine (x, x);
}
__attribute__((target("avx512f,avx512vl"))) long wide (long x) {
  return windows_style (x, x) + combine (x, x);
}
""",
    "global": """long keep_global (long x) {
  sentinel = x;
  return combine (x, x) + sentinel;
}
""",
}
CASES = (
    ("plain", "-std=gnu++98", "-O0", "-g0", "-m64"),
    ("plain", "-std=c++11", "-O0", "-g3", "-m32"),
    ("plain", "-std=c++14", "-Og", "-g", "-m32", "-mregparm=3"),
    ("plain", "-std=c++17", "-O2", "-g0", "-m64", "-foptimize-sibling-calls"),
    ("exception", "-std=c++20", "-O0", "-g", "-m64", "-fexceptions"),
    ("exception", "-std=c++23", "-O2", "-g3", "-m32", "-fexceptions"),
    ("target", "-std=c++26", "-O0", "-g0", "-m64"),
    ("target", "-std=c++20", "-Os", "-g", "-m64", "-mavx2"),
    ("plain", "-std=c++20", "-O3", "-g", "-m64", "-ffixed-r9", "-fcall-saved-r10"),
    ("plain", "-std=c++20", "-O2", "-g0", "-m64", "-fno-plt", "-fno-omit-frame-pointer"),
    ("global", "-std=gnu++17", "-O0", "-g", "-m64"),
    ("plain", "-std=c++20", "-O0", "-g", "-m64", "-fchecking=2"),
)


def program(kind):
    lead = 'register long sentinel __asm__ ("r12");\n' if kind == "global" else ""
    return (lead + SOURCE.read_text() + EXTRA[kind]).encode()


def run(a):
    os.umask(0o077)
    need(not a.report.exists() and not a.report.is_symlink(), "choose a fresh report")
    need(bool(a.base) == bool(a.trial), "supply both independent binaries or neither")
    paired = a.paired.resolve(strict=True)
    images = {"0": paired, "1": paired}
    for role in ("base", "trial", "audit"):
        path = getattr(a, role)
        if path:
            images[role] = path.resolve(strict=True)
    pins = {k: digest(path) for k, path in images.items()}
    need(len(set(pins.values())) == len(pins) - 1, "duplicate control or audit binary")
    rows = []
    with TemporaryDirectory(dir=a.report.parent) as directory:
        root = Path(directory).resolve()
        prefix = "-fdebug-prefix-map=" + str(root) + "=/build"
        for kind, *flags in CASES:
            data = program(kind)
            (root / "settings.ii").write_bytes(data)
            expected = stats = None
            for role, path in images.items():
                _, product, audit = sample(path, root, role, (*COMMON, prefix, *flags))
                if expected is None:
                    expected = product
                need(product == expected, "different assembly or diagnostics")
                need(not product["diagnostic_bytes"], "unexpected warning")
                if role == "audit":
                    stats = audit
                    need(stats["calls"], "no local verification")
                    if "-fchecking=2" in flags or kind == "global":
                        need(stats["matched"] == 0, "failed to take the fallback")
                    else:
                        need(stats["skipped"], "no skipped definitions")
            rows.append(dict(kind=kind, flags=flags, source=sha256(data).hexdigest(),
                             products=expected, audit=stats))
    need(all(digest(path) == pins[k] for k, path in images.items()), "compiler changed")
    totals = None
    if a.audit:
        totals = {key: sum(r["audit"][key] for r in rows) for key in FIELDS}
        need(totals["restored"] and totals["skipped"], "incomplete ownership coverage")
    with a.report.open("x") as out:
        json.dump(dict(images=pins, cases=rows, totals=totals), out, sort_keys=True, indent=2)
        out.write("\n")
    print("matched", len(rows), "cases,", len(pins), "states,", totals)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("paired", type=Path)
    cli.add_argument("report", type=Path)
    cli.add_argument("--base", type=Path)
    cli.add_argument("--trial", type=Path)
    cli.add_argument("--audit", type=Path)
    run(cli.parse_args())
