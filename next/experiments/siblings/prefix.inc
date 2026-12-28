// SPDX-License-Identifier: GPL-3.0-or-later
// Only a single literal #include of a simple local basename. No main-file
// macros, declarations, path components, continuations or line directives.
bool
igcc_single_include ()
{
  const char begin[] = "#include \"";
  if (igcc_cut <= sizeof (begin) + 1
      || memcmp (igcc_prefix, begin, sizeof (begin) - 1)
      || igcc_prefix[igcc_cut - 2] != '"' || igcc_prefix[igcc_cut - 1] != '\n')
    return false;
  for (size_t i = sizeof (begin) - 1; i < igcc_cut - 2; ++i)
    if (!(ISALNUM (igcc_prefix[i]) || igcc_prefix[i] == '_'
          || igcc_prefix[i] == '-' || igcc_prefix[i] == '.'))
      return false;
  return true;
}
