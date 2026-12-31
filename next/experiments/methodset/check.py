#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the handoff from rejected candidates to GCC, including errors."""
from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess

from run import SUITE

HEAD = "template<int> struct Tag {};\n"
SET = "".join(f"int f(Tag<{k}>);" for k in range(12))
CASES = (
    ("oldest-match", False, "struct C {"+SET+"int f(Tag<0>);};"),
    ("type-alias", False, "typedef Tag<0> Alias; struct C {"+SET+"int f(Alias);};"),
    ("same-args-static", False, "struct C {"+SET+"static int f(Tag<0>);};"),
    ("cv", True, "struct C {"+SET+"int f(Tag<0>) const;};"),
    ("ref-qualifier", True, "struct C {"+SET+"int f(Tag<12>) &; int f(Tag<12>) &&;};"),
    ("using", True, "struct B {int f(Tag<0>);}; struct C:B {using B::f;"+SET+"};"),
    ("inherited-ctor", True, "struct B {B(int);}; struct C:B {using B::B;"+SET+"};"),
    ("template", True, "struct C {template<class T> int f(T);"+SET+"int f(Tag<13>);};"),
    ("common-prefix", False, "struct C {"+SET.replace("f(","f(int,")+"int f(int,Tag<0>);};"),
    ("varargs", True, "struct C {"+SET+"int f(Tag<0>,...);};"),
    ("earlier-error", False, "struct C { Missing q;"+SET+"int f(Tag<0>);};"),
    ("explicit-object", True, "struct C {"+SET+"int f(this C&,Tag<12>);};"),
)


def check(base, probe, directory, text, good, standard):
    path = directory/"test.cc"
    path.write_text(HEAD+text+"\n")
    dep, asm = directory/"probe.d", directory/"probe.s"
    reference = None
    for image, side in ((base,None),(probe,0),(probe,1)):
        for p in (asm,dep):
            p.unlink(missing_ok=True)
        env = dict(PATH="/usr/bin:/bin", LC_ALL="C", SOURCE_DATE_EPOCH="1750000000",
                   TMPDIR=str(directory))
        if side is not None:
            env[SUITE.selector] = str(side)
        command = [image, "-quiet", "-std="+standard, "-nostdinc", "-O2", "-frandom-seed=1",
                   "-fdiagnostics-color=never", "-MD", dep, "-MT", "probe.o", path, "-o", asm]
        p = subprocess.run(command, env=env, cwd=directory, capture_output=True, timeout=60)
        stderr = p.stderr
        if side is not None:
            marker = SUITE.marker+str(side).encode()+b"\n"
            if stderr.count(marker)!=1 or stderr.count(SUITE.marker)!=1:
                raise ValueError("selector")
            stderr = stderr.replace(marker,b"")
        if (p.stdout or p.returncode != int(not good) or b"internal compiler error" in stderr
                or (not good and b"error:" not in stderr)
                or (good and not all(q.exists() and q.stat().st_size for q in (asm,dep)))):
            raise ValueError("unexpected result")
        product = (p.returncode,stderr, *(q.read_bytes() if q.exists() else None for q in (asm,dep)))
        if reference is not None and product!=reference:
            raise ValueError("different diagnostic or product")
        reference = product


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("base",type=Path)
    cli.add_argument("probe",type=Path)
    args = cli.parse_args()
    with TemporaryDirectory() as tmp:
        for name, good, text in CASES:
            try:
                check(args.base.resolve(),args.probe.resolve(),Path(tmp).resolve(),text,good,
                      "gnu++23" if name=="explicit-object" else "gnu++20")
            except ValueError as exc:
                raise ValueError(name) from exc
    print(len(CASES), "cases matched base and both selectors")
