// A pointer can skip lookup only between clear_marks and finalizers.
// A collision is a miss. The authoritative marks still live in the GC pages.
// A check pass consults ggc_marked_p independently for every expected hit.
namespace {
static uintptr_t igcc_recent[65536];
static unsigned igcc_recent_mask;
static bool igcc_recent_verify;
static unsigned long long igcc_recent_lookups, igcc_recent_hits;

static inline bool
igcc_recently_marked (const void *p)
{
  if (!igcc_recent_mask || !p)
    return false;
  uintptr_t value = reinterpret_cast<uintptr_t> (p);
  unsigned index = ((value >> 4) ^ (value >> 18)) & igcc_recent_mask;
  uintptr_t &slot = igcc_recent[index];
  if (igcc_recent_verify)
    ++igcc_recent_lookups;
  if (value != slot)
    {
      // No callback between this assignment and GCC's normal bitmap access.
      slot = value;
      return false;
    }
  if (igcc_recent_verify)
    {
      ++igcc_recent_hits;
      if (!ggc_marked_p (p))
        {
          fputs ("igcc-mark: inconsistent bitmap\n", stderr);
          _exit (125);
        }
    }
  return true;
}

static void
igcc_mark_roots ()
{
  const char *setting = getenv ("IGCC_EXPERIMENT_MARK");
  if (!setting || !strcmp (setting, "off"))
    {
      ggc_mark_roots ();
      return;
    }
  igcc_recent_verify = !strncmp (setting, "check-", 6);
  if (igcc_recent_verify)
    setting += 6;
  unsigned n = (!strcmp (setting, "small") ? 1024
                : !strcmp (setting, "medium") ? 8192
                : !strcmp (setting, "large") ? 65536 : 0);
  if (!n || igcc_recent_mask)
    _exit (125);
  memset (igcc_recent, 0, sizeof (igcc_recent[0]) * n);
  igcc_recent_lookups = igcc_recent_hits = 0;
  igcc_recent_mask = n - 1;
  ggc_mark_roots ();
  igcc_recent_mask = 0;
  if (igcc_recent_verify)
    fprintf (stderr, "igcc-mark %u %llu %llu\n",
             n, igcc_recent_lookups, igcc_recent_hits);
}
}
