#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate two private source files for the GCC 16.2 system-header lookup trial."""
from argparse import ArgumentParser
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

HERE = Path(__file__).resolve().parent
PINS = {
    "libcpp/files.cc": "fea8b715758698e16ccaf97b54c7cdf181eb18116c5a75c28ae78f4f10b3c90d",
    "libcpp/internal.h": "49d670a0ea4bca100fdd76772b249664091d1adf545d234fabdfe8b019dfc9aa",
    "libcpp/include/cpplib.h": "f5730bda92674f1f8b1d21b445c311219e7492bd8be4ff84f6da66e6974dfdaf",
    "libiberty/lrealpath.c": "a6f81d53c05787946f5a2260ddec290316eceac0640ca0175778265e44340cb1",
}
FOLD = {
    "lean": "2483386d6d2e66f2c68d00d5cb35ba647b49af8e4551e18c0e22d2aad0f0a1ef",
    "audit": "a55e53c62e09f279977968b3f9ef456b9c630828763823fcc93ee2925094a431",
}
MODES = ("base", "paired", "lean", "audit", "counts")
SELECTOR = """static const bool igcc_pathmiss_enabled = [] {
  const char *s = getenv ("IGCC_TEST_PATHMISS");
  if (!s)
    return false;
  if (strcmp (s, "0") && strcmp (s, "1"))
    abort ();
  fprintf (stderr, "igcc-pathmiss-mode=%c\\n", *s);
  return *s == '1';
} ();"""


def edit(text, before, after, count=1):
    if text.count(before) != count:
        raise ValueError("unexpected source boundary " + before[:50])
    return text.replace(before, after)


def transform(text, mode):
    if mode not in MODES:
        raise ValueError("unknown mode")
    if mode == "base":
        return text
    selector = SELECTOR if mode == "paired" else "static constexpr bool igcc_pathmiss_enabled = true;"
    if mode in ("counts", "audit"):
        selector = "#define IGCC_PATHMISS_AUDIT\n" + selector
    if mode == "counts":
        selector = "#define IGCC_PATHMISS_COUNTS\n" + selector
    signature = "static char *\nmaybe_shorter_path (const char * file)"
    finish = text.index("\n}", text.index(signature)) + 2
    old = "char * canonical_path = maybe_shorter_path (path);"
    updated = "char * canonical_path = igcc_shorter_path (path);"
    text = edit(text, old, updated)
    return (text[:finish] + "\n\n" + selector + "\n" + (HERE / "filter.inc").read_text()
            + text[finish:])


def generate(root, mode):
    units = {}
    for name, digest in PINS.items():
        raw = (root / name).read_bytes()
        if sha256(raw).hexdigest() != digest:
            raise ValueError("expected the pinned GCC 16.2 " + name)
        if name == "libcpp/files.cc":
            units[name] = transform(raw.decode(), mode).encode()
    spec = spec_from_file_location("foldreuse", HERE.parent / "foldreuse/generate.py")
    fold = module_from_spec(spec)
    spec.loader.exec_module(fold)
    folding = "audit" if mode == "audit" else "lean"
    result = fold.generate(root, folding)
    if sha256(result).hexdigest() != FOLD[folding]:
        raise ValueError("expected the validated foldreuse source")
    units["gcc/cp/cp-gimplify.cc"] = result
    return units


def write(root, out, mode):
    root = root.resolve()
    if any(ord(c) < 32 or c in ('"', '\\') for c in str(root)):
        raise ValueError("unsupported source path")
    if out.resolve().is_relative_to(root):
        raise ValueError("choose an output outside the source tree")
    units = generate(root, mode)
    out.mkdir(mode=0o700)
    for source, body in units.items():
        with (out / Path(source).name).open("xb") as f:
            f.write(f'#line 1 "{root}/{source}"\n'.encode() + body)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("mode", choices=MODES)
    args = cli.parse_args()
    write(args.root, args.out, args.mode)
