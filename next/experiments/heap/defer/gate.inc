// SPDX-License-Identifier: GPL-3.0-or-later
// Only defer a normally due, non-forced collection. A real sweep resets the allowance.
static size_t igcc_next_probe;

static bool
igcc_may_wait (size_t used, bool allowed)
{
  const size_t mib = (size_t) 1024 * 1024;
  if (allowed && used < 3072 * mib)
    {
      if (used < igcc_next_probe)
        return true;
      int saved_errno = errno;
      bool room = igcc_probe_room ();
      errno = saved_errno;
      if (room)
        {
          igcc_next_probe = used + 128 * mib;
          return true;
        }
    }
  igcc_next_probe = 0;
  return false;
}
