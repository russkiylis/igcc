// SPDX-License-Identifier: GPL-3.0-or-later
// Match discarded single-line notices without editing a source buffer.
// The caller already parsed both sequences with igcc_skip_banners.
static bool
igcc_notice_line (const uchar *p, size_t n)
{
  const char mark[] = "// Copyright (C) ";
  const size_t bytes = sizeof (mark) - 1;
  if (n <= bytes || n >= 100 || p[n - 1] == ' ' || memcmp (p, mark, bytes))
    return false;
  for (size_t i = bytes; i < n; ++i)
    if (p[i] < 32 || p[i] > 126 || p[i] == '\\' || p[i] == '?')
      return false;
  return true;
}

static bool
igcc_same_notices (const uchar *a, size_t left, const uchar *b, size_t right)
{
  if (left == right && !memcmp (a, b, left))
    return true;
  while (left && right)
    {
      const auto x = static_cast<const uchar *> (memchr (a, '\n', left));
      const auto y = static_cast<const uchar *> (memchr (b, '\n', right));
      if (!x || !y)
        return false;
      size_t m = x - a, n = y - b;
      if ((m != n || memcmp (a, b, m))
          && !(igcc_notice_line (a, m) && igcc_notice_line (b, n)))
        return false;
      left -= m + 1;
      right -= n + 1;
      a = x + 1;
      b = y + 1;
    }
  return !left && !right;
}
