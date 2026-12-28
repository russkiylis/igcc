// SPDX-License-Identifier: GPL-3.0-or-later
// A single private header is already in the dependency vector. Do not
// disturb stdc-predef.h or the shared header and its transitive includes.
bool
igcc_header_dep (mkdeps *d, const char *old_path, const char *new_path)
{
  unsigned index = 0;
  if (!d)
    return false;
  for (unsigned i = 1; i < d->deps.size (); ++i)
    {
      if (!strcmp (new_path, d->deps[i]))
        return false;
      if (!strcmp (old_path, d->deps[i]))
        {
          if (index)
            return false;
          index = i;
        }
    }
  if (!index)
    return false;
  free (const_cast<char *> (d->deps[index]));
  d->deps[index] = xstrdup (new_path);
  return true;
}
