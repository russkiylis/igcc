// SPDX-License-Identifier: GPL-3.0-or-later
// Included in libcpp/lex.cc, in the Linux research binary only.
// Keep the real main buffer and its line map on the stack at the boundary.
// No cache key is implied.  The caller must keep *all other inputs* fixed.
namespace {
  cpp_buffer *igcc_main;
  uchar *igcc_prefix;
  size_t igcc_cut;
  bool igcc_pending;
  char *igcc_replacement;
}

bool
igcc_arm (cpp_reader *r, size_t bytes)
{
  cpp_buffer *b = r->buffer;
  while (b && b->prev)
    b = b->prev;
  if (!b || !bytes || !b->file || b->file != r->main_file || b->from_stage3
      || b->next_line != b->buf || bytes >= size_t (b->rlimit - b->buf)
      || b->buf[bytes - 1] != '\n' || igcc_main)
    return false;

  // Save the original bytes.  _cpp_clean_line modifies its input.
  igcc_prefix = XNEWVEC (uchar, bytes);
  memcpy (igcc_prefix, b->buf, bytes);
  igcc_cut = bytes;
  igcc_main = b;
  return true;
}

static bool
igcc_at_boundary (cpp_reader *r, cpp_buffer *b)
{
  if (b != igcc_main || b->next_line != b->buf + igcc_cut)
    return false;
  if (r->state.skipping || r->state.in_deferred_pragma
      || r->state.parsing_args || r->state.in_directive
      || r->context != &r->base_context || r->keep_tokens || r->lookaheads
      || r->overlaid_buffer || b->if_stack || b->timestamp)
    return false;
  igcc_pending = true;
  return true;
}

bool
igcc_paused ()
{
  return igcc_pending;
}

// Each child owns one fresh input. Keep the original allocation reachable
// until the normal pop, which pairs it with _cpp_file::buffer_start.
static void
igcc_release_source ()
{
  free (igcc_replacement);
}

bool
igcc_reload (cpp_reader *r)
{
  cpp_buffer *b = r->buffer;
  if (!igcc_pending || !b || b != igcc_main || !b->need_line
      || b->next_line != b->buf + igcc_cut || r->lookaheads || r->keep_tokens
      || r->context != &r->base_context || r->overlaid_buffer)
    return false;
  const char *path = _cpp_get_file_path (b->file);
  struct stat st;
  if (stat (path, &st) || !S_ISREG (st.st_mode) || st.st_size > 8388608)
    return false;
  // Use libcpp's conversion and padding, including the vector scanner's
  // sentinel. Leave stale line notes alone until _cpp_clean_line resets them.
  cpp_converted_source src
    = cpp_get_converted_source (path, CPP_OPTION (r, input_charset));
  if (!src.data || src.len < igcc_cut
      || memcmp (igcc_prefix, src.data, igcc_cut) || atexit (igcc_release_source))
    {
      free (src.to_free);
      return false;
    }
  igcc_replacement = src.to_free;
  *_cpp_get_file_stat (b->file) = st;
  b->buf = reinterpret_cast<uchar *> (src.data);
  b->next_line = b->buf + igcc_cut;
  b->rlimit = b->buf + src.len;
  igcc_pending = false;
  igcc_main = nullptr;
  return true;
}
