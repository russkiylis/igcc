// SPDX-License-Identifier: GPL-3.0-or-later
// Nested experiment. Retain both file buffers and stop immediately after a
// literal include in the private header, before its first declaration.
static size_t igcc_nested_cut;

// Allow only blank lines and strictly ASCII single-line comments. No
// escaped newlines or trigraphs can join two lines under any -std mode.
static size_t
igcc_skip_banners (const uchar *s, size_t pos, size_t n)
{
  while (pos < n)
    {
      if (s[pos] == '\n')
        ++pos;
      else if (pos + 1 < n && s[pos] == '/' && s[pos + 1] == '/')
        {
          pos += 2;
          while (pos < n && s[pos] != '\n')
            {
              uchar c = s[pos++];
              if (c < 32 || c > 126 || c == '\\' || c == '?')
                return n;
            }
        }
      else
        break;
    }
  return pos;
}

static bool
igcc_inner (cpp_buffer *b)
{
  if (!igcc_main || b->prev != igcc_main || !b->file || b->from_stage3
      || igcc_main->next_line != igcc_main->buf + igcc_cut
      || b->next_line <= b->buf || b->next_line >= b->rlimit
      || b->sysp || b->return_at_eof)
    return false;
  const uchar *s = b->buf;
  size_t n = b->next_line - s;
  if (n >= 8192)
    return false;
  size_t pos = igcc_skip_banners (s, 0, n);
  const char once[] = "#pragma once\n";
  const char incl[] = "#include \"";
  if (n - pos <= sizeof (once) || memcmp (s + pos, once, sizeof (once) - 1))
    return false;
  pos = igcc_skip_banners (s, pos + sizeof (once) - 1, n);
  if (n - pos <= sizeof (incl) + 1 || memcmp (s + pos, incl, sizeof (incl) - 1)
      || s[n - 2] != '"' || s[n - 1] != '\n')
    return false;
  pos += sizeof (incl) - 1;
  if (!ISALNUM (s[pos]) && s[pos] != '_')
    return false;
  for (; pos < n - 2; ++pos)
    if (!(ISALNUM (s[pos]) || s[pos] == '_' || s[pos] == '-' || s[pos] == '.'))
      return false;
  igcc_nested_cut = n;
  return true;
}

size_t
igcc_inner_size ()
{
  return igcc_nested_cut;
}

// The sole difference permitted in the outer prefix is the stem of the
// private header, derived from the requested source's actual basename.
static size_t
igcc_check_pair (cpp_reader *r, const char *data, size_t len)
{
  const uchar *src = reinterpret_cast<const uchar *> (data);
  size_t pos = igcc_skip_banners (igcc_prefix, 0, igcc_cut);
  const char incl[] = "#include \"";
  if (igcc_cut - pos <= sizeof (incl) + 1
      || memcmp (igcc_prefix + pos, incl, sizeof (incl) - 1))
    return 0;
  pos += sizeof (incl) - 1;
  const char *name = _cpp_get_file_name (r->buffer->file);
  size_t n = strlen (name);
  if (pos + n + 2 > len || memcmp (igcc_prefix, src, pos)
      || memcmp (name, src + pos, n)
      || src[pos + n] != '"' || src[pos + n + 1] != '\n')
    return 0;
  return pos + n + 2;
}
