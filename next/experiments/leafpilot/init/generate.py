#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Insert the isolated startup experiment into GCC 16.2 toplev.cc."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

PIN = "932825f12e1666583c385749845a24ec2fe3e06e071f84016fc972c72bc4f053"
ENTRY = "int\ntoplev::main (int argc, char **argv)\n{"
START = """  const bool batch = argc >= 2 && !strcmp (argv[1], "--igcc-pilot-batch");
  if (batch && (argc < 4 || (strcmp (argv[2], "warm")
                            && strcmp (argv[2], "fork")
                            && strcmp (argv[2], "exec"))))
    return 119;
  const bool warm = batch && !strcmp (argv[2], "warm");
  if (batch && !warm)
    igcc_batch (argc, argv, !strcmp (argv[2], "exec"));
"""
ARGV = """  unique_argv original_argv (dupargv (argv));

  expandargv (&argc, &argv);"""
HOLD = """  char *initial[] = {argv[0], nullptr};
  unique_argv original_argv (dupargv (warm ? initial : argv));
  if (!warm)
    expandargv (&argc, &argv);"""
SPLIT = """  if (warm)
    {
      igcc_batch (argc, argv, false);
      global_dc->set_original_argv (unique_argv (dupargv (argv)));
      expandargv (&argc, &argv);
    }

"""


def render(source):
    data = source.read_bytes()
    if sha256(data).hexdigest() != PIN:
        raise ValueError("expected GCC 16.2.0 gcc/toplev.cc")
    if any(x in str(source) for x in ('"', "\\", "\r", "\n")):
        raise ValueError("unsupported source path")
    code = data.decode()
    helper = Path(__file__).with_name("batch.inc").read_text()
    anchor = "  /* Convert the options to an array.  */"
    for old, new in ((ENTRY, helper + "\n" + ENTRY + "\n" + START),
                     (ARGV, HOLD), (anchor, SPLIT + anchor)):
        if code.count(old) != 1:
            raise ValueError("ambiguous insertion point")
        line = data[:data.index(old.encode())].count(b"\n") + old.count("\n") + 2
        code = code.replace(old, new + f"\n#line {line}")
    return f'#line 1 "{source}"\n' + code


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("dest", type=Path)
    args = cli.parse_args()
    body = render(args.root / "gcc/toplev.cc")
    with args.dest.open("x") as out:
        out.write(body)
