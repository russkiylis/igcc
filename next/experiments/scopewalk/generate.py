#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Count two scope traversals in an isolated GCC 16.2 compiler."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

PIN = 'bd1ddecb6ee1f3d61c0187b6cdd8c19a6a0fa3312755170053d55574cbcfae9c'
TRACK = r'''
#include <time.h>
namespace {
  using igcc_num = unsigned long long;
  static inline igcc_num igcc_tick () {
    struct timespec v;
    if (clock_gettime (CLOCK_MONOTONIC, &v)) __builtin_trap ();
    return (igcc_num)v.tv_sec*1000000000ULL + v.tv_nsec;
  }
  struct scope_sample {
    igcc_num calls, steps, max_depth, zero, one, missing, elapsed;
    void add(unsigned depth, igcc_num ns, bool miss = false) {
      ++calls;
      steps += depth;
      if (depth > max_depth) max_depth = depth;
      zero += depth == 0;
      one += depth == 1;
      missing += miss;
      elapsed += ns;
    }
    void emit(const char *name) const {
      fprintf(stderr, "scope-probe %s %llu %llu %llu %llu %llu %llu %llu\n",
              name,calls,steps,max_depth,zero,one,missing,elapsed);
    }
  };
  struct scope_profile {
    scope_sample leave, push, pop;
    ~scope_profile () {
      leave.emit("leave");
      push.emit("push");
      pop.emit("pop");
    }
  };
  static scope_profile igcc_scopes;
}
'''

def render(data, baseline=False):
    if sha256(data).hexdigest() != PIN:
        raise ValueError("expected pristine GCC 16.2 name-lookup.cc")
    if baseline:
        return data.decode()
    # A form feed is not a new source line.
    lines = [row+"\n" for row in data.decode().split("\n")[:-1]]

    def after(n, anchor, code):
        if anchor not in lines[n-1]:
            raise ValueError("unexpected source anchor")
        lines[n-1] += code + "\n#line %d\n" % (n+1)

    after(37, '#include "bitmap.h"', TRACK)
    start = '      const auto igcc_start=igcc_tick (); unsigned igcc_depth=0;'
    after(5036, '{', start)
    lines[5044] = lines[5044].replace('scope->kind', '(++igcc_depth,scope->kind)')
    after(5049, '}', '      igcc_scopes.leave.add(igcc_depth, igcc_tick()-igcc_start, !class_binding_level);')
    for name, begin, inner, end in (('push',5864,5872,5885), ('pop',5923,5931,5943)):
        after(begin, '*save_template_parm = 0;', start)
        after(inner, 'save_template_parm = b;', '          ++igcc_depth;')
        after(end, '}', '      igcc_scopes.%s.add(igcc_depth, igcc_tick()-igcc_start);' % name)
    return ''.join(lines)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--base", action="store_true")
    args = parser.parse_args()
    path = args.source/"gcc/cp/name-lookup.cc"
    body = render(path.read_bytes(), args.base)
    with args.output.open("x") as out:
        out.write(f'#line 1 "{path}"\n' + body)
