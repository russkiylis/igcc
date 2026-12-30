#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Observe skipped tokens, search paths and volatile inputs in GCC 16.2."""
from hashlib import sha256
from pathlib import Path
from argparse import ArgumentParser

HERE=Path(__file__).resolve().parent
INCPATH="7929b14f494ae8a1aa39f0077604e4e36a962aeae1e1ff675665310d2a4d701d"
PINS={"macro":"c3742009c5993d4fc8f0e99321456dab00cf2e2dde30c7c93a1f8ce71a779c76",
      "directives":"f31cd8832c33898f295e608d93fcfbe352cdaec2227ef9979ff954abe3a93e23",
      "files":"fea8b715758698e16ccaf97b54c7cdf181eb18116c5a75c28ae78f4f10b3c90d",
      "lex":"aff3d5604a17fdb8d18740a5fc7fc2edaf9c84e60f13086d2fe64d9a33f63190"}


def change(s,anchor,new):
    if s.count(anchor)!=1:
        raise ValueError("changed hook site")
    return s.replace(anchor,new)


def render(name,data):
    if sha256(data).hexdigest()!=PINS[name]:
        raise ValueError("expected 16.2 with exp2 patches: "+name)
    s=data.decode()
    if name in ("macro","directives"):
        marker='#include "internal.h"'
        s=change(s,marker,marker+'\nextern void igcc_trace_search (char, const char *);')
        sites=(("    case BT_TIMESTAMP:","    case BT_TIME:","    case BT_HAS_EMBED:")
               if name=="macro" else ("do_pragma_dependency (cpp_reader *pfile)\n{",))
        for marker in sites:
            s=change(s,marker,marker+"\n      igcc_trace_search ('x', \"\");")
    elif name=="files":
        k="/* A singly-linked list for all searches for a given file name, with"
        s=change(s,k,(HERE/"regions.inc").read_text()+"\n"+k)
        s=change(s,k,(HERE/"lookups.inc").read_text()+"\n"+k)
        for marker,addition in (
            ("      /* We try to canonicalize system headers.","      igcc_trace_search ('h', path);"),
            ("  if (stat (pchname, &st) == 0)","  igcc_trace_search ('p', pchname);"),
            ("  if (CPP_OPTION (pfile, remap) && (path = remap_filename (pfile, file)))",
             "  if (CPP_OPTION (pfile, remap) || file->dir->construct || file->embed)\n"
             "    igcc_trace_search ('x', \"\");"),
            ("      if ((file->path = func (pfile, header, &file->dir)) != NULL)",
             "      igcc_trace_search ('x', \"\");")):
            s=change(s,marker,addition+"\n"+marker)
        k="  if (!has_unique_contents (pfile, file, type == IT_IMPORT, loc))"
        s=change(s,k+"\n    return false;",k+"\n    {\n      igcc_trace_search ('x', \"\");\n      return false;\n    }")
        k="  buffer->to_free = file->buffer_start;"
        s=change(s,k,k+"\n  igcc_regions ().opened (file);")
    else:
        k="enum spell_type\n{"
        s=change(s,k,"extern void igcc_skipped_decimal (const cpp_buffer *, const cpp_token *);\n\n"+k)
        k="      if (!pfile->state.skipping || result->type == CPP_EOF)\n\tbreak;"
        s=change(s,k,k+"""
      /* Only discarded ordinary tokens. Directives and deferred pragmas
         returned above, including conditions on subsequent elif branches.  */
      if (result->type == CPP_NUMBER && !pfile->lookaheads
          && !pfile->state.parsing_args && result != &pfile->directive_result)
        igcc_skipped_decimal (pfile->buffer, result);""")
    return s.encode()


def prepare(root,dest):
    data={n:render(n,(root/"libcpp"/(n+".cc")).read_bytes()) for n in PINS}
    inc=(root/"gcc/incpath.cc").read_bytes()
    if sha256(inc).hexdigest()!=INCPATH:
        raise ValueError("expected GNU 16.2.0 incpath.cc")
    marker="      if (HOST_STAT_FOR_64BIT_INODES (cur->name, &st))"
    data["incpath"]=change(inc.decode(),marker,
        "      extern void igcc_trace_search (char, const char *);\n"
        "      igcc_trace_search ('i', cur->name);\n"+marker).encode()
    dest.mkdir(mode=0o700)
    for name,buf in data.items():
        (dest/(name+".cc")).write_bytes(buf)


if __name__=="__main__":
    cli=ArgumentParser()
    cli.add_argument("source",type=Path)
    cli.add_argument("dest",type=Path)
    a=cli.parse_args()
    prepare(a.source,a.dest)
