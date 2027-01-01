#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Rebuild the exp2 page allocator and its clearing entry points in isolation."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
PINS = {
    "ggc-page": "2399e808a15540137bfc85ea25084a18c7f035f25c39de7126c3688ddea3948f",
    "ggc-common": "c9558c1e2e429c07d04488c474a9ba99a205d92ccc72659d937b82daae39d4e1",
}
MODES = ("base", "plain", "trial", "slot", "grouped")
ORIGINAL = """  void *buf = ggc_internal_alloc (size, f, s, n PASS_MEM_STAT);
  memset (buf, 0, size);"""
TRY = """  void *buf = igcc_try_alloc (size, f);
  if (!buf)
    buf = igcc_alloc_fallback (size, f, s, n PASS_MEM_STAT);
"""
DEFAULT = """  memset (buf, 0, size);"""
EXACT = """  if (size == 40)
    memset (buf, 0, 40);
  else if (size == 32)
    memset (buf, 0, 32);
  else if (size == 168)
    memset (buf, 0, 168);
  else if (size == 24)
    memset (buf, 0, 24);
  else if (size == 48)
    memset (buf, 0, 48);
  else
    memset (buf, 0, size);"""
GROUPED = """  if (size >= 32 && size <= 64)
    {
      memset (buf, 0, 32);
      memset ((char *) buf + size - 32, 0, 32);
    }
  else if (size >= 16 && size <= 31)
    {
      memset (buf, 0, 16);
      memset ((char *) buf + size - 16, 0, 16);
    }
  else if (size == 168)
    memset (buf, 0, 168);
  else
    memset (buf, 0, size);"""
SLOW = """static __attribute__ ((noinline)) void *
igcc_alloc_fallback (size_t size, void (*f)(void *), size_t s, size_t n
                     MEM_STAT_DECL)"""
RAW = """
{
  if (void *buf = igcc_try_alloc (size, f))
    return buf;
  return igcc_alloc_fallback (size, f, s, n PASS_MEM_STAT);
}

"""


def source(file, pin):
    data = file.read_bytes()
    if sha256(data).hexdigest() != pin:
        raise ValueError("expected the exp2-patched GCC 16.2 " + file.name)
    if any(c in str(file) for c in ('"', "\\", "\n", "\r")):
        raise ValueError("invalid source name")
    return data.decode()


def line(file, code, position):
    number = code[:position].count("\n") + 1
    return f'#line {number} "{file}"\n'


def render(root, mode):
    if mode not in MODES:
        raise ValueError("unexpected allocation mode")
    files = {name: root / "gcc" / (name + ".cc") for name in PINS}
    units = {name: source(files[name], pin) for name, pin in PINS.items()}
    if mode != "base":
        page, common = units["ggc-page"], units["ggc-common"]
        file, other = files["ggc-page"], files["ggc-common"]
        start = page.index("/* Allocate a chunk of memory of SIZE bytes.")
        decl = page.index("#ifdef HAVE_ATTRIBUTE_ALIAS", start)
        body = page.index("\n{\n", decl)
        end = page.index("\n#ifdef HAVE_ATTRIBUTE_ALIAS", body)
        clear = ""
        if mode != "slot":
            a = common.index("/* Allocate a block of memory, then clear it.")
            b = common.index("/* Resize a block of memory,", a)
            clear = common[a:b]
            if clear.count(ORIGINAL) != 2:
                raise ValueError("unexpected cleared allocation definitions")
            fill = {"plain": DEFAULT, "trial": EXACT, "grouped": GROUPED}[mode]
            clear = line(other, common, a) + clear.replace(ORIGINAL, TRY + fill)
            units["ggc-common"] = common[:a] + line(other, common, b) + common[b:]
        hot = (HERE / "slot.inc").read_text()
        units["ggc-page"] = (page[:start] + SLOW + page[body:end] + "\n" + hot +
                             "\n" + clear + line(file, page, start) + page[start:body] +
                             RAW + line(file, page, end + 1) + page[end+1:])
    return {name: line(files[name], data, 0) + data for name, data in units.items()}


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("mode", choices=MODES)
    args = cli.parse_args()
    for name, text in render(args.root.resolve(strict=True), args.mode).items():
        with (args.output / (name + ".cc")).open("x") as stream:
            stream.write(text)
