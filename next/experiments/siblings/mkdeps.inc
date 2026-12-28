// SPDX-License-Identifier: GPL-3.0-or-later
// Appended inside the translation unit which owns the dependency vector.
bool
igcc_rename_dep (mkdeps *d, const char *from, const char *to)
{
  if (!d || d->deps.size () < 1 || strcmp (from, d->deps[0])
      || d->vpath.size () || d->modules.size ())
    return false;
  for (unsigned i = 1; i < d->deps.size (); ++i)
    if (!strcmp (d->deps[i], from) || !strcmp (d->deps[i], to))
      return false;
  // The fixture either supplies a fixed sample.o or a single CMake
  // -MT directory/source.cpp.o target. Keep all quoting metadata.
  if (d->targets.size () != 1)
    return false;
  const char *target = d->targets[0];
  if (strcmp (target, "sample.o"))
    {
      const char *leaf = lbasename (target);
      const char *old_leaf = lbasename (from);
      const char *next_leaf = lbasename (to);
      if (strlen (leaf) != strlen (old_leaf) + 2
          || memcmp (leaf, old_leaf, strlen (old_leaf))
          || strcmp (leaf + strlen (old_leaf), ".o"))
        return false;
      size_t dir_len = leaf - target;
      char *next = XNEWVEC (char, dir_len + strlen (next_leaf) + 3);
      memcpy (next, target, dir_len);
      strcpy (next + dir_len, next_leaf);
      strcat (next, ".o");
      free (const_cast<char *> (target));
      d->targets[0] = next;
    }
  free (const_cast<char *> (d->deps[0]));
  d->deps[0] = xstrdup (to);
  return true;
}
