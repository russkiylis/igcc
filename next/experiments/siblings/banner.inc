// SPDX-License-Identifier: GPL-3.0-or-later
// The fixture contains identical copyright comments and either a local
// header or a quoted include from the parent directory. Source files stay
// in the same folder. The include spelling is never read from a request.
bool
igcc_single_include ()
{
  size_t pos = 0;
  while (pos < igcc_cut)
    {
      if (igcc_prefix[pos] == '\n')
        {
          ++pos;
          continue;
        }
      if (pos + 2 >= igcc_cut || igcc_prefix[pos] != '/' || igcc_prefix[pos + 1] != '/')
        break;
      pos += 2;
      while (pos < igcc_cut && igcc_prefix[pos] != '\n')
        {
          uchar c = igcc_prefix[pos++];
          if (c < 32 || c > 126 || c == '\\' || c == '?')
            return false;
        }
    }
  const char begin[] = "#include \"";
  if (igcc_cut - pos <= sizeof (begin) + 1
      || memcmp (igcc_prefix + pos, begin, sizeof (begin) - 1)
      || igcc_prefix[igcc_cut - 2] != '"' || igcc_prefix[igcc_cut - 1] != '\n')
    return false;
  pos += sizeof (begin) - 1;
  if (igcc_cut - pos > 5 && !memcmp (igcc_prefix + pos, "../", 3))
    pos += 3;
  if (!ISALNUM (igcc_prefix[pos]) && igcc_prefix[pos] != '_')
    return false;
  for (; pos < igcc_cut - 2; ++pos)
    if (!(ISALNUM (igcc_prefix[pos]) || igcc_prefix[pos] == '_'
          || igcc_prefix[pos] == '-' || igcc_prefix[pos] == '.'))
      return false;
  return true;
}
