// SPDX-License-Identifier: GPL-3.0-or-later
// Qt 6 qmlcachegen emits the resource path in a one-line comment. Allow
// its length to change, but require the same first header on the same
// physical line. Do not trim, convert or rewrite the user's input.
static size_t
igcc_qml_header (const void *data, size_t len)
{
  const uchar *p = static_cast<const uchar *> (data);
  const char start[] = "// /";
  const char tail[] = ".qml\n#include <QtQml/qqmlprivate.h>\n";
  size_t pos = sizeof (start) - 1;
  if (len < pos || memcmp (p, start, pos) != 0)
    return 0;

  const size_t first = pos;
  while (pos < len && pos < 1024)
    {
      const uchar c = p[pos];
      if (c == '.')
        {
          const size_t end = pos + sizeof (tail) - 1;
          if (pos > first && p[pos - 1] != '/' && end <= len
              && !memcmp (p + pos, tail, sizeof (tail) - 1))
            return end;
        }
      else if (!(c >= 'a' && c <= 'z') && !(c >= 'A' && c <= 'Z')
               && !(c >= '0' && c <= '9')
               && c != '/' && c != '_' && c != '-')
        return 0;
      ++pos;
    }
  return 0;
}

static bool
igcc_qml_parent ()
{
  return !igcc_inside_header && igcc_cut
         && igcc_qml_header (igcc_prefix, igcc_cut) == igcc_cut;
}
