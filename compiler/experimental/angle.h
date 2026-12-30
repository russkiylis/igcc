// SPDX-License-Identifier: GPL-3.0-or-later
// After a sibling header's "#pragma once", recognize a single literal
// #include <Name> or #include <Module/Name>. The whole consumed prefix,
// including banners and the directive, must still match in files.cc.
// No decoding, filename lookup, path rewriting or macro expansion here.
static bool
igcc_angle_include (const unsigned char *s, size_t n)
{
  const char start[] = "#include <";
  if (n < sizeof (start) + 2 || n >= 8192
      || s[n - 2] != '>' || s[n - 1] != '\n'
      || memcmp (s, start, sizeof (start) - 1) != 0)
    return false;

  bool first = true;
  for (size_t i = sizeof (start) - 1; i < n - 2; ++i)
    {
      unsigned char c = s[i];
      if ((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z')
          || (c >= '0' && c <= '9') || c == '_')
        first = false;
      else if (first)
        return false;
      else if (c == '/')
        first = true;
      else if (c != '-' && !(c == '.' && s[i - 1] != '.'))
        return false;
    }
  return !first;
}
