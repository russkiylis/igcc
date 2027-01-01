#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Materialize exactly one GCC 16.2.0 translation unit for the native pilot."""
from argparse import ArgumentParser
from difflib import unified_diff
from hashlib import sha256
from pathlib import Path

UNIT = "gcc/cp/name-lookup.cc"
PRISTINE = "bd1ddecb6ee1f3d61c0187b6cdd8c19a6a0fa3312755170053d55574cbcfae9c"
PATCHED = "6e9b886391130835f258797028f7bd9217b0cc0e0c30d10632c1098b43b8ca76"
MAPPED = "9b3eb328754e2e16e0eb16436520e6334f393ad06c182558191fa4d347f70d9a"
GUARD = Path(__file__).with_name("guard.inc")
ANCHOR = b"  class_type = scope->this_entity;\n\n"
MARKER = b"  /* Get the type binding.  */\n"


def checked(data, pin):
    if sha256(data).hexdigest() != pin:
        raise ValueError("unexpected GCC 16.2.0 source or pilot guard")
    return data


def render(path, base=False, diff=False):
    original = checked(path.read_bytes(), PRISTINE)
    result = original
    if not base:
        if original.count(ANCHOR + MARKER) != 1:
            raise ValueError("ambiguous class lookup")
        start = original.index(ANCHOR + MARKER) + len(ANCHOR)
        guard = GUARD.read_bytes() + b"\n"
        result = checked(original[:start] + guard + original[start:], PATCHED)
        if not diff:
            line = original[:start].count(b"\n") + 1
            result = checked(result.replace(MARKER, f"#line {line}\n".encode() + MARKER), MAPPED)
    if diff:
        return "".join(unified_diff(original.decode().splitlines(True), result.decode().splitlines(True),
                                    "a/" + UNIT, "b/" + UNIT)).encode()
    if any(ch in str(path) for ch in ('"', "\\", "\r", "\n")):
        raise ValueError("unsupported GCC source path")
    return f'#line 1 "{path}"\n'.encode() + result


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--base", action="store_true")
    parser.add_argument("--diff", action="store_true")
    args = parser.parse_args()
    unit = render(args.source / UNIT, args.base, args.diff)
    with args.output.open("xb") as output:
        output.write(unit)
