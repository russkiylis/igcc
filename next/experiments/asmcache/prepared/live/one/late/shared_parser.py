#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Render a private lab6 parser. Keep the standard compiler and its object files unchanged."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
INPUT = HERE.parents[6]/"compiler/lab5/gcc/cp/parser.cc"
PIN = "9c1e30c104fcf75db717afc320465c48531854d26c660eb861feb2deb2f2d528"


def render(path=INPUT):
    original = path.read_bytes()
    if sha256(original).hexdigest() != PIN:
        raise ValueError("other parser source")
    text = original.decode()

    def replace(a, b):
        nonlocal text
        if text.count(a) != 1:
            raise ValueError("parser layout")
        text = text.replace(a, b)

    point = '#include "system.h"'
    replace(point, point+'''
#include <sys/resource.h>
#include <sys/wait.h>
#ifdef __linux__
#include <sys/mman.h>
#endif''')
    point = "namespace {\n  bool igcc_requested;"
    replace(point, '''// A plugin must explicitly arm the shared route before checkpointing.
static int igcc_late_role;
static bool igcc_shared_armed;
extern "C" int igcc_late_role_16 (int);
extern "C" int
igcc_late_role_16 (int arm)
{
  if (arm == 1 && !igcc_shared_armed && !igcc_late_role)
    {
      igcc_shared_armed = true;
      return 0;
    }
  return !arm && igcc_shared_armed ? igcc_late_role : -1;
}

'''+point)
    point = "  void\n  igcc_checkpoint (cp_parser *parser)"
    replace(point, (HERE/"shared.inc").read_text()+"\n"+point)
    replace("    char mode = 0;", "    igcc_shared_header shared = {};\n    char mode = 0;")
    point = """        if (n == 0 || (n == 1 && request == 'q'))
          _exit (0);"""
    replace(point, """        if (n == 0 || (n == 1 && request == 'q'))
          {
            if (shared.child)
              igcc_refuse ("checkpoint not retired");
            _exit (0);
          }
        if (shared.retired)
          igcc_refuse ("checkpoint already retired");""")
    point = "        const bool promote = n == 1 && request == 'p';"
    replace(point, """        const bool launch = n == 1 && request == 'a';
        if (launch)
          {
            if (!igcc_shared_armed || mode || igcc_deep || !igcc_single_include ())
              igcc_refuse ("unsupported shared checkpoint");
            request = 's';
            shared.open_channels ();
          }
        else if (igcc_shared_armed)
          {
            if (n != 1 || !shared.child)
              igcc_refuse ("missing primary");
            if (request == 'r')
              {
                shared.retire ();
                continue;
              }
            if (request == 'b' || request == 'e')
              {
                shared.resume (request);
                continue;
              }
            if (request != 's' || shared.inspected || !shared.recorded)
              igcc_refuse ("invalid inspection order");
          }
"""+point)
    point = "            if (ftruncate (fd, offset) || lseek (fd, offset, SEEK_SET) != offset)"
    replace(point, """            if (launch)
              shared.start_child ();
            else if (shared.child)
              shared.start_probe (fd);
"""+point)
    point = "        int status;\n        struct rusage usage = {};"
    replace(point, """        if (launch)
          {
            shared.adopt (pid);
            continue;
          }
"""+point)
    point = "        printf (\"done %d %ld %ld %ld %ld\\n\", result, usage.ru_maxrss,"
    replace(point, """        if (shared.child)
          shared.inspected = !result;
"""+point)
    return text.encode()


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    a = cli.parse_args()
    content = render()
    with a.output.open("xb") as fp:
        fp.write(content)
