// SPDX-License-Identifier: GPL-3.0-or-later
// Legacy Darwin realpath can resolve a missing final component.
#if (defined (__linux__) && defined (__GLIBC__)) || (defined (__APPLE__) && defined (__DARWIN_UNIX03) && __DARWIN_UNIX03)
#ifdef IGCC_PATHMISS_COUNTS
static struct igcc_pathmiss_counters
{
  unsigned long long calls, missing;
  ~igcc_pathmiss_counters ()
  {
    fprintf (stderr, "igcc-pathmiss-counts %llu %llu\n", calls, missing);
  }
} igcc_pathmiss_stats;
#endif

static inline bool
igcc_path_missing (const char *file)
{
  int saved = errno;
  struct stat metadata;
  bool missing = stat (file, &metadata) != 0 && errno == ENOENT;
#ifdef IGCC_PATHMISS_COUNTS
  ++igcc_pathmiss_stats.calls;
  igcc_pathmiss_stats.missing += missing;
#endif
  if (!missing)
    errno = saved;
  return missing;
}
#endif

static inline char *
igcc_shorter_path (const char *file)
{
#if (defined (__linux__) && defined (__GLIBC__)) || (defined (__APPLE__) && defined (__DARWIN_UNIX03) && __DARWIN_UNIX03)
  if (igcc_pathmiss_enabled && igcc_path_missing (file))
    {
      // A missing path cannot resolve. On failure lrealpath returns a
      // copy of the unchanged spelling, which is never strictly shorter.
      // Do not infer anything about PCH validity or future lookups.
#ifdef IGCC_PATHMISS_AUDIT
      if (maybe_shorter_path (file))
        abort ();
#endif
      return NULL;
    }
#endif
  return maybe_shorter_path (file);
}
