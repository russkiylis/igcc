// SPDX-License-Identifier: GPL-3.0-or-later
struct igcc_walk_counter
{
  unsigned long long walks, calls, duplicates, promoted;
};
static struct igcc_walk_totals
{
  igcc_walk_counter bins[2];
  unsigned long long local, storage;
  ~igcc_walk_totals ()
  {
    fprintf (stderr, "igcc-shortwalk-counts %llu %llu", local, storage);
    for (const auto &r : bins)
      fprintf (stderr, " %llu %llu %llu %llu",
               r.walks, r.calls, r.duplicates, r.promoted);
    fprintf (stderr, "\n");
  }
} igcc_walk_stats;

void
igcc_walk_observe (unsigned kind, unsigned long long calls,
                   unsigned long long dup, bool spilled,
                   unsigned local, unsigned storage)
{
  igcc_walk_stats.local = local;
  igcc_walk_stats.storage = storage;
  auto &r = igcc_walk_stats.bins[kind];
  ++r.walks;
  r.calls += calls;
  r.duplicates += dup;
  r.promoted += spilled;
}
