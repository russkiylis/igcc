// SPDX-License-Identifier: GPL-3.0-or-later
// ASCII only. Keep the comments, line layout and shared include literal.
// Skip no declaration and never read beyond the private buffer.
struct igcc_guard_layout
{
  size_t start, length, after_name, after_define, end;

  bool parse (const uchar *s, size_t available)
  {
    const size_t n = available < 8192 ? available : 8192;
    size_t pos = igcc_skip_banners (s, 0, n);
    const char test[] = "#ifndef ";
    const char define[] = "\n#define ";
    const char include[] = "#include ";
    if (n - pos < sizeof (test) || memcmp (s + pos, test, sizeof (test) - 1))
      return false;
    start = pos += sizeof (test) - 1;
    if (s[pos] < 'A' || s[pos] > 'Z')
      return false;
    while (pos < n && ((s[pos] >= 'A' && s[pos] <= 'Z')
                        || (s[pos] >= '0' && s[pos] <= '9') || s[pos] == '_'))
      ++pos;
    length = pos - start;
    if (length < 3 || length > 63 || memcmp (s + pos - 2, "_H", 2)
        || n - pos < sizeof (define) + length
        || memcmp (s + pos, define, sizeof (define) - 1))
      return false;
    pos += sizeof (define) - 1;
    if (memcmp (s + pos, s + start, length) || s[pos + length] != '\n')
      return false;
    after_name = pos + length;
    after_define = after_name + 1;
    pos = igcc_skip_banners (s, after_define, n);
    if (n - pos < sizeof (include) + 4
        || memcmp (s + pos, include, sizeof (include) - 1))
      return false;
    pos += sizeof (include) - 1;
    if (s[pos] != '"' && s[pos] != '<')
      return false;
    uchar terminator = s[pos++] == '"' ? '"' : '>';
    if (!ISALNUM (s[pos]) && s[pos] != '_')
      return false;
    while (pos < n && s[pos] != terminator)
      {
        uchar c = s[pos++];
        if (!(ISALNUM (c) || c == '_' || c == '-' || c == '.' || c == '+' || c == '/'))
          return false;
        if (pos < n && (c == '.' || c == '/') && c == s[pos])
          return false;
      }
    if (pos + 2 >= n || s[pos + 1] != '\n')
      return false;
    end = pos + 2;
    return true;
  }

  bool same (const uchar *a, const igcc_guard_layout &other, const uchar *b) const
  {
    // Both parsed spans have exactly "\n#define " between the two tokens.
    return (start == other.start && !memcmp (a, b, start)
            && end - after_name == other.end - other.after_name
            && !memcmp (a + after_name, b + other.after_name, end - after_name));
  }
};
