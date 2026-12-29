#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Match short notices and preserve the source range of a renamed guard."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

HERE=Path(__file__).resolve().parent
PIN="6b5540fce39612036e8e77fdb3cde653c01433ff467367fa0c5c0522c1360af1"


def generate(src):
    if sha256(src).hexdigest()!=PIN:
        raise ValueError("expected first guarded lex.cc")
    s=src.decode()
    def update(a,b):
        nonlocal s
        if s.count(a)!=1:
            raise ValueError("bad context "+a[:38])
        s=s.replace(a,b)
    marker="struct igcc_guard_layout"
    update(marker,(HERE/"notice.inc").read_text()+"\n"+(HERE/"define.inc").read_text()+"\n"+marker)
    update("  if (!igcc_guard_frame (r, igcc_guard_node, replacement))",
           """  if (!igcc_guard_range (r, igcc_original_macro, igcc_layout.length, next.length)
      || !igcc_guard_frame (r, igcc_guard_node, replacement))""")
    update("    return (start == other.start && !memcmp (a, b, start)",
           """    const size_t directive = sizeof ("#ifndef ") - 1;
    return (start >= directive && other.start >= directive
            && igcc_same_notices (a, start - directive, b, other.start - directive)""")
    update("""  pos += sizeof (incl) - 1;
  const char *name = _cpp_get_file_name (r->buffer->file);""",
           """  size_t limit = len < 8192 ? len : 8192;
  size_t next = igcc_skip_banners (src, 0, limit);
  if (limit - next <= sizeof (incl) + 1
      || memcmp (src + next, incl, sizeof (incl) - 1)
      || !igcc_same_notices (igcc_prefix, pos, src, next))
    return 0;
  pos = next + sizeof (incl) - 1;
  const char *name = _cpp_get_file_name (r->buffer->file);""")
    update("if (pos + n + 2 > len || memcmp (igcc_prefix, src, pos)",
           "if (pos + n + 2 > limit")
    update("// The sole difference permitted in the outer prefix is the stem of the",
           "// Also permit corresponding short copyright lines before the")
    return s.encode()


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("source",type=Path)
    cli.add_argument("output",type=Path)
    opts=cli.parse_args()
    source=generate(opts.source.read_bytes())
    with opts.output.open("xb") as f:
        f.write(source)
