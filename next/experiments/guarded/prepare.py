#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Use pinned launch libcpp inputs for a fixed-file trial with the lab4 parser. Never edit GCC."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

HERE=Path(__file__).resolve().parent
PINS={
    "files":"ad8eee26d0df23beda88283e8526966abc91c492114543f3bb18870544b92dea",
    "lex":"deb2ed0fc6d2c1babe42a462c6b17564e43476a44e74d5049db3f5b96d6b43e3",
    "directives":"f31cd8832c33898f295e608d93fcfbe352cdaec2227ef9979ff954abe3a93e23",
    "symtab":"006987dd5863baf9520478a27958f9d450fbf76b90eed3fe6917e6c7315ff1d9",
}


def update(s,old,new):
    if s.count(old)!=1:
        raise ValueError("unrecognized libcpp context "+repr(old[:72]))
    return s.replace(old,new)


def part(name):
    return (HERE/(name+".inc")).read_text()+"\n"


def lexer(s):
    head,rest=s.split("static bool\nigcc_inner (cpp_buffer *b)\n")
    _,tail=rest.split("size_t\nigcc_inner_size ()\n")
    s=head+part("guards")+part("guarded-cut")+"size_t\nigcc_inner_size ()\n"+tail
    s=update(s,"? !igcc_inner (b)","? !igcc_inner (r, b)")
    return update(s,"|| r->overlaid_buffer || b->if_stack || b->timestamp)",
                    "|| r->overlaid_buffer || (!igcc_inside_header && b->if_stack) || b->timestamp)")


def files(s):
    decl="extern size_t igcc_inner_size ();"
    s=update(s,decl,decl+"\nextern size_t igcc_switch_guard (cpp_reader *, const uchar *, size_t);")
    s=update(s,"!prev->once_only || prev->cmacro","prev->once_only || prev->cmacro")
    s=update(s,"""  size_t n = strlen (from);
  if (n <= 4 || strcmp (from + n - 4, ".cpp")
      || strlen (prev->path) != n - 2 || strncmp (prev->path, from, n - 4)
      || strcmp (prev->path + n - 4, ".h")""",
                """  size_t n = strlen (from), m = strlen (to);
  if (n <= 4 || m <= 4 || strcmp (from + n - 4, ".cpp") || strcmp (to + m - 4, ".cpp")
      || strncmp (prev->path, from, n - 4))
    return false;
  const char *suffix = prev->path + n - 4;
  if ((strcmp (suffix, "_p.h") && strcmp (suffix, ".h"))""")
    s=update(s,'  strcpy (path + strlen (path) - 4, ".h");','  strcpy (path + m - 4, suffix);')
    s=update(s,"|| st.st_size <= off_t (cut) || st.st_size > 8388608)","|| st.st_size <= 0 || st.st_size > 8388608)")
    s=update(s,"""      || !read_file (r, next, 0) || next->st.st_size <= off_t (cut)
      || memcmp (inner->buf, next->buffer, cut))""",
                """      || !read_file (r, next, 0) || next->st.st_size <= 0 || next->st.st_size > 8388608)
    return false;
  size_t position = igcc_switch_guard (r, next->buffer, next->st.st_size);
  if (!position || position >= size_t (next->st.st_size))""")
    s=update(s,"  _cpp_mark_file_once_only (r, next);",
                "  // A later #undef must make a subsequent include possible.")
    return update(s,"inner->next_line = inner->buf + cut;","inner->next_line = inner->buf + position;")


def symbols(s):
    start="hashnode\nht_lookup_with_hash ("
    head,tail=s.split(start)
    if tail.count("return node;")!=3:
        raise ValueError("symbol lookup changed")
    return head+part("symbols")+start+tail.replace("return node;","return igcc_guard_return (node);",2)


def generate(root,fast):
    raw={k:((fast if k in ("lex","files") else root/"libcpp")/(k+".cc")).read_bytes() for k in PINS}
    if {k:sha256(v).hexdigest() for k,v in raw.items()}!=PINS:
        raise ValueError("expected GCC 16.2 and pinned launch libcpp inputs")
    transforms={"lex":lexer,"files":files,"symtab":symbols,
                "directives":lambda s:s+"\n"+part("conditional")}
    return {k:transforms[k](data.decode()).encode() for k,data in raw.items()}


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    for name in ("source","fast","out"):
        cli.add_argument(name,type=Path)
    opts=cli.parse_args()
    units=generate(opts.source,opts.fast)
    for k,data in units.items():
        with (opts.out/(k+".cc")).open("xb") as handle:
            handle.write(data)
