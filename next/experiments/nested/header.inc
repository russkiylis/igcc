// SPDX-License-Identifier: GPL-3.0-or-later
// Both suspended buffers are live. Switch the private header first, then
// let the sibling machinery switch the outer translation unit as usual.
extern size_t igcc_inner_size ();
extern bool igcc_header_dep (mkdeps *, const char *, const char *);

static bool
igcc_private_header (cpp_reader *r, const char *from, const char *to)
{
  cpp_buffer *inner = r->buffer;
  _cpp_file *prev = inner->file;
  const size_t cut = igcc_inner_size ();
  if (!inner->prev || !inner->need_line || !prev || !prev->name || !prev->path
      || !prev->dir || prev->dir->sysp || !prev->once_only || prev->cmacro
      || prev->stack_count != 1 || prev->pchname || inner->from_stage3
      || !cut || inner->next_line != inner->buf + cut || r->quote_ignores_source_dir)
    return false;
  size_t n = strlen (from);
  if (n <= 4 || strcmp (from + n - 4, ".cpp")
      || strlen (prev->path) != n - 2 || strncmp (prev->path, from, n - 4)
      || strcmp (prev->path + n - 4, ".h")
      || strcmp (prev->name, lbasename (prev->path)))
    return false;
  if (!strcmp (from, to))
    return true;

  char *path = xstrdup (to);
  strcpy (path + strlen (path) - 4, ".h");
  struct stat st;
  if (lstat (path, &st) || !S_ISREG (st.st_mode)
      || st.st_size <= off_t (cut) || st.st_size > 8388608)
    return false;

  location_t where;
  if (!igcc_detach (r, prev, where))
    return false;
  _cpp_file *next = _cpp_find_file (r, lbasename (path), prev->dir, 0,
                                    _cpp_FFK_NORMAL, where);
  if (!next || _cpp_find_failed (next) || next->stack_count || next->fd < 0
      || next->dir != prev->dir || next->pchname || next->once_only
      || next->cmacro || !next->path || strcmp (next->path, path)
      || !read_file (r, next, 0) || next->st.st_size <= off_t (cut)
      || memcmp (inner->buf, next->buffer, cut))
    return false;

  // The old file has not actually been included in this translation unit.
  // In particular, do not suppress it if the new header includes it later.
  if (!has_unique_contents (r, next, false, 0)
      || !igcc_header_dep (r->deps, prev->path, next->path))
    return false;
  unsigned count = 0;
  for (line_map_uint_t i = 0; i < LINEMAPS_ORDINARY_USED (r->line_table); ++i)
    {
      line_map_ordinary *map = LINEMAPS_ORDINARY_MAP_AT (r->line_table, i);
      if (map->to_file && !strcmp (map->to_file, prev->path))
        {
          map->to_file = next->path;
          ++count;
        }
    }
  if (!count)
    return false;
  next->header_unit = -1;
  next->stack_count = 1;
  next->buffer_valid = false;
  _cpp_mark_file_once_only (r, next);
  // Keep the old spelling and bytes alive for all existing references in
  // this short-lived child. The normal pop releases the replacement buffer.
  inner->file = next;
  inner->to_free = next->buffer_start;
  inner->buf = next->buffer;
  inner->cur = inner->line_base = inner->next_line = inner->buf + cut;
  inner->rlimit = inner->buf + next->st.st_size;
  return true;
}
