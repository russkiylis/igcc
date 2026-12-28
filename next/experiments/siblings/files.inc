// SPDX-License-Identifier: GPL-3.0-or-later
// Appended to files.cc in a separate experiment. Keep the original
// file table entry intact so its lookup key and allocation stay valid.
extern bool igcc_rename_dep (mkdeps *, const char *, const char *);
extern bool igcc_saw_base_file;

bool
igcc_sibling (cpp_reader *r, const char *from, const char *to)
{
  cpp_buffer *b = r->buffer;
  _cpp_file *old = r->main_file;
  if (!b || b->prev || !old || b->file != old || old->stack_count != 1
      || old->once_only || old->cmacro || CPP_OPTION (r, main_search)
      || !old->name || !old->path || strcmp (old->name, from)
      || strcmp (old->path, from) || igcc_saw_base_file)
    return false;
  if (!strcmp (from, to))
    return true;

  // No file-name rewriting inside strings, code or diagnostics. Select
  // a real fresh main file, in the same directory, with a new table key.
  struct stat st;
  if (lstat (to, &st) || !S_ISREG (st.st_mode))
    return false;
  _cpp_file *next = _cpp_find_file (r, to, &r->no_search_path, 0, _cpp_FFK_NORMAL, 0);
  if (!next || _cpp_find_failed (next) || next->stack_count || next->fd < 0
      || !next->path || strcmp (next->path, to) || next->pchname)
    return false;
  close (next->fd);
  next->fd = -1;
  if (!igcc_rename_dep (r->deps, from, to))
    return false;
  unsigned changed = 0;
  line_maps *maps = r->line_table;
  for (line_map_uint_t i = 0; i < LINEMAPS_ORDINARY_USED (maps); ++i)
    {
      line_map_ordinary *map = LINEMAPS_ORDINARY_MAP_AT (maps, i);
      if (map->to_file && !strcmp (map->to_file, from))
        {
          map->to_file = to;
          ++changed;
        }
    }
  if (!changed)
    return false;
  next->header_unit = -1;
  next->stack_count = 1;
  r->main_file = b->file = next;
  // The old main file still owns the prefix buffer. The replacement
  // returned by cpp_get_converted_source is released by the child.
  b->to_free = nullptr;
  return true;
}
