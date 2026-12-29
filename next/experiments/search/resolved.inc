// SPDX-License-Identifier: GPL-3.0-or-later
// Two hard links can give __FILE__ and nested quote includes different meanings.
// Keep the spelling GCC actually uses, even if it decided not to shorten it.

static void
igcc_note_spelling (const char *original, const char *shorter)
{
  if (!igcc_recording || igcc_unsupported)
    return;
  igcc_input *rec = igcc_inputs;
  if (!rec || strcmp (rec->path, original) || (rec->error && shorter))
    {
      igcc_unsupported = true;
      return;
    }
  // A still-missing path cannot supply a canonical name on this Linux host.
  // Its stat failure is checked before a prefix can be used again.
  if (rec->error)
    return;
  if (!shorter)
    {
      rec->spelling = rec->path;
      return;
    }
  size_t n = strlen (shorter) + 1;
  if (n > (8u << 20) - igcc_bytes)
    {
      igcc_unsupported = true;
      return;
    }
  rec->spelling = xstrdup (shorter);
  igcc_bytes += n;
}

static bool
igcc_same_spelling (const igcc_input *rec)
{
  if (!rec->spelling)
    return true;
  char *shorter = maybe_shorter_path (rec->path);
  bool same = !strcmp (rec->spelling, shorter ? shorter : rec->path);
  free (shorter);
  return same;
}
