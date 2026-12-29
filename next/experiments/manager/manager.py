#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Skip identity updates and the empty current-function callback in GCC's pass manager."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
PIN = "facb2b07df162fc9f9fa9478e602900e81a34de48ad99200f45dac7d42e179fc"

OLD_TODO = """  if (flags)
    do_per_function (execute_function_todo, (void *)(size_t) flags);"""
NEW_TODO = """  if (igcc_m.count && flags)
    ++igcc_n.work;

  // Only the local callback.  A global pass may still need to free
  // dominator data on each of the other functions, even with checking off.
  if ((igcc_m.mask & igcc_current) && flags == TODO_verify_il
      && !flag_checking && current_function_decl && cfun
      && current_function_decl == cfun->decl)
    {
      // Keep the assertions made by execute_function_todo itself.
      gcc_assert (!need_ssa_update_p (cfun));
      gcc_assert (dom_info_state (cfun, CDI_POST_DOMINATORS) == DOM_NONE);
      if (igcc_m.count)
        ++igcc_n.empty;
    }
  else if (flags)
    do_per_function (execute_function_todo, (void *)(size_t) flags);"""

OLD_PROPERTIES = "  do_per_function (update_properties_after_pass, pass);"
NEW_PROPERTIES = """  if (igcc_m.count)
    ++igcc_n.passes;
  // No function changes when the value is (old | 0) & ~0.
  // This includes an entire call-graph walk for some global passes.
  if ((igcc_m.mask & igcc_masks) && !pass->properties_provided
      && !pass->properties_destroyed)
    {
      if (igcc_m.count)
        {
          if (current_function_decl)
            ++igcc_n.local;
          else
            ++igcc_n.whole;
        }
    }
  else
    do_per_function (update_properties_after_pass, pass);"""


def generate(data):
    if sha256(data).hexdigest() != PIN:
        raise ValueError("expected GCC 16.2 passes.cc")
    src = data.decode()
    anchor = "using namespace gcc;\n"
    for old,new in ((anchor,anchor+"\n"+(HERE/"policy.inc").read_text()),
                    (OLD_TODO, NEW_TODO), (OLD_PROPERTIES, NEW_PROPERTIES)):
        if src.count(old) != 1:
            raise ValueError("unexpected pass manager shape")
        src = src.replace(old, new)
    return src.encode()


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("input", type=Path)
    cli.add_argument("output", type=Path)
    opts = cli.parse_args()
    new = generate(opts.input.read_bytes())
    with opts.output.open("xb") as f:
        f.write(new)
