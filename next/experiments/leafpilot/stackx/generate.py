#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Combine register allocation and call scanning over the pilot3 sources."""
from argparse import ArgumentParser
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

HERE = Path(__file__).resolve().parent
PILOT = HERE.parent
UNITS = ("ira", "df-scan", "ira-costs", "ggc-page", "ggc-common")
MODES = {
    "base": ("base", "base"),
    "duo": ("trial", "base"),
    "trio": ("trial", "trial"),
    "pairduo": ("paired", "base"),
    "paired": ("paired", "paired"),
    "auditduo": ("audit", "base"),
    "audit": ("audit", "audit"),
}
SELECT = r'''extern const unsigned igcc_stackx_mode = [] () -> unsigned {
  const char *p = getenv ("IGCC_TEST_STACKX");
  if (!p)
    return 0;
  if (p[0] < '0' || p[0] > '@LAST' || p[1])
    abort ();
  fprintf (stderr, "igcc-stackx-mode=%c/@LAST\n", p[0]);
  return p[0] - '0';
} ();
'''
EXTERN = "extern const unsigned igcc_stackx_mode;\n"


def load(name, path):
    spec = spec_from_file_location(name, path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def change(text, old, new):
    if not old or text.count(old) != 1:
        raise ValueError(f"selector changed {old[:32]}")
    return text.replace(old, new)


def stock_cost(root):
    path = root / "gcc/ira-costs.cc"
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != "234e7f97ab15dbf8725e453a58880b7377ee5c518fe77f2dbab71af5aac17333":
        raise ValueError("unrecognized IRA costs source")
    return f'#line 1 "{path}"\n' + raw.decode()


def render(root, mode):
    ir = load("stackx_ira", PILOT / "iramove/generate.py")
    df = load("stackx_df", PILOT / "callprefix/generate.py")
    heap = load("stackx_heap", PILOT.parent / "heap/defer/generate.py")
    if mode not in MODES:
        raise ValueError("unknown mode")
    code, weights = MODES[mode]
    if weights == "base":
        costs = stock_cost(root)
    else:
        special = load("stackx_cost", PILOT / "costrow/generate.py")
        costs = special.render(root, weights)
    pieces = {"ira": ir.render(root, code), "df-scan": df.render(root, code),
              "ira-costs": costs, **heap.render(root, "trial")}
    if tuple(pieces) != UNITS:
        raise ValueError("unexpected backend members")
    if code == "paired":
        last = "2" if weights == "paired" else "1"
        changed = change(pieces["ira"], ir.SELECT, SELECT.replace("@LAST", last))
        pieces["ira"] = change(changed, "igcc_iramove_active", "(igcc_stackx_mode != 0)")
        changed = change(pieces["df-scan"], df.SELECT, EXTERN)
        pieces["df-scan"] = change(changed, "igcc_call_active", "(igcc_stackx_mode != 0)")
        if weights == "paired":
            changed = change(pieces["ira-costs"], special.SELECT, EXTERN)
            pieces["ira-costs"] = change(changed, "igcc_costrow_active", "(igcc_stackx_mode == 2)")
        if sum(s.count('getenv ("IGCC_TEST_') for s in pieces.values()) != 1:
            raise ValueError("expected one switch")
    return pieces


def write(root, out, mode):
    root = root.resolve(strict=True)
    if out.is_symlink() or out.resolve().is_relative_to(root):
        raise ValueError("select a separate output path")
    data = render(root, mode)
    out.mkdir(mode=0o700)
    for item, source in data.items():
        with (out / (item + ".cc")).open("x") as file:
            file.write(source)
    (out / "mode").write_text(mode + "\n")


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("mode", choices=MODES)
    args = cli.parse_args()
    write(args.root, args.out, args.mode)
