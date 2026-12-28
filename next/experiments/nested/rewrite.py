# SPDX-License-Identifier: GPL-3.0-or-later
"""Extend the isolated sibling compiler with one suspended private header."""
from pathlib import Path

HERE = Path(__file__).resolve().parent


def patch(units, change, before):
    source = units["lex"]
    source = before(source, "static bool\nigcc_at_boundary", (HERE/"cut.inc").read_text()+"\n")
    source = change(source, "if (b != igcc_main || b->next_line != b->buf + igcc_cut)",
                    "if (!igcc_inner (b))")
    source = change(source, """  cpp_buffer *b = r->buffer;
  if (!igcc_pending || !b || b != igcc_main || !b->need_line""",
                    """  cpp_buffer *b = r->buffer->prev;
  if (!igcc_pending || !b || b != igcc_main || !b->need_line""")
    source = change(source, """  if (!src.data || src.len < igcc_cut
      || memcmp (igcc_prefix, src.data, igcc_cut) || atexit (igcc_release_source))""",
                    """  size_t outer = src.data ? igcc_check_pair (r, src.data, src.len) : 0;
  if (!outer || atexit (igcc_release_source))""")
    source = change(source, "  b->next_line = b->buf + igcc_cut;",
                    "  b->cur = b->line_base = b->next_line = b->buf + outer;")
    units["lex"] = source

    code = units["files"]
    code = before(code, "extern bool igcc_rename_dep", (HERE/"detach.inc").read_text()+"\n"+
                  (HERE/"header.inc").read_text()+"\n")
    code = change(code, "  _cpp_file *next = _cpp_find_file (r, to, &r->no_search_path, 0, _cpp_FFK_NORMAL, 0);",
                  """  location_t where;
  if (!igcc_detach (r, old, where))
    return false;
  _cpp_file *next = _cpp_find_file (r, to, &r->no_search_path, 0, _cpp_FFK_NORMAL, where);""")
    code = change(code, "  cpp_buffer *b = r->buffer;\n  _cpp_file *old = r->main_file;",
                  "  cpp_buffer *b = r->buffer->prev;\n  _cpp_file *old = r->main_file;")
    code = change(code, "|| strcmp (old->path, from) || igcc_saw_base_file)",
                  "|| strcmp (old->path, from) || igcc_saw_base_file\n"
                  "      || !igcc_private_header (r, from, to))")
    units["files"] = code
    units["mkdeps"] += "\n" + (HERE/"dependency.inc").read_text()
    # The old single-file protocol expects the main buffer to be on top.
    # Never resume this separate experiment without validating a sibling.
    units["parser"] = change(units["parser"], "(request != 'c' && request != 's')", "request != 's'")
