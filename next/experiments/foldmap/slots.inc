// SPDX-License-Identifier: GPL-3.0-or-later
// Private replacement for the first few probes of cp_fold's three maps.
// GCC still owns a deletable map per flag combination. It holds overflows.
// No slot pointer may escape past a recursive fold or a cache reset.
namespace {
struct igcc_fold_counts
{
  unsigned long long queries, hits, misses, outside, outside_hits;
  unsigned long long stores, inserted, replaced, spilled, probes;
  unsigned long long created, cleared, peak;
};

static igcc_fold_counts igcc_fold_stats;

static void
igcc_fold_print ()
{
  const auto &s = igcc_fold_stats;
  fprintf (stderr, "igcc-foldmap %llu %llu %llu %llu %llu %llu %llu"
           " %llu %llu %llu %llu %llu %llu\n",
           s.queries, s.hits, s.misses, s.outside, s.outside_hits,
           s.stores, s.inserted, s.replaced, s.spilled, s.probes,
           s.created, s.cleared, s.peak);
}

struct igcc_fold_policy
{
  unsigned mask, limit;
  bool check;
};

static igcc_fold_policy
igcc_fold_select ()
{
  const char *s = getenv ("IGCC_EXPERIMENT_FOLDMAP");
  if (!s || !*s || !strcmp (s, "normal"))
    return {0, 0, false};
  if (!strcmp (s, "direct"))
    return {1023, 1, false};
  if (!strcmp (s, "near"))
    return {1023, 4, false};
  if (!strcmp (s, "wide"))
    return {8191, 4, false};
  if (!strcmp (s, "count") && !atexit (igcc_fold_print))
    return {1023, 4, true};
  abort ();
}

static const igcc_fold_policy igcc_fold_mode = igcc_fold_select ();

struct igcc_fold_row
{
  tree key;
  tree value;
  unsigned generation;
};

struct igcc_fold_index
{
  igcc_fold_row rows[8192];
  unsigned generation;
  unsigned occupied;

  // No individual removals. A key that spilled on its first store can
  // never acquire an empty local slot before both maps are reset.
  void reset (bool created)
  {
    if (!++generation)
      {
        for (auto &row : rows)
          row.generation = 0;
        ++generation;
      }
    if (igcc_fold_mode.check)
      {
        occupied = 0;
        if (created)
          ++igcc_fold_stats.created;
        else
          ++igcc_fold_stats.cleared;
      }
  }

  igcc_fold_row *position (tree key)
  {
    const auto &p = igcc_fold_mode;
    size_t addr = size_t (key);
    unsigned first = unsigned ((addr >> 4) ^ (addr >> 15));
    for (unsigned j = 0; j < p.limit; ++j)
      {
        if (p.check)
          ++igcc_fold_stats.probes;
        igcc_fold_row *row = &rows[(first + j) & p.mask];
        if (row->generation != generation || row->key == key)
          return row;
      }
    return nullptr;
  }

  template <typename Map>
  tree *get (Map *backing, tree key)
  {
    const auto &p = igcc_fold_mode;
    if (!p.limit)
      return backing->get (key);

    igcc_fold_row *row = position (key);
    tree *answer = row
      ? (row->generation == generation ? &row->value : nullptr)
      : backing->get (key);
    if (p.check)
      {
        auto &s = igcc_fold_stats;
        ++s.queries;
        if (row)
          {
            tree *expected = backing->get (key);
            if (!!answer != !!expected || (answer && *answer != *expected))
              abort ();
            if (answer)
              ++s.hits;
            else
              ++s.misses;
          }
        else
          {
            ++s.outside;
            s.outside_hits += answer != nullptr;
          }
      }
    return answer;
  }

  template <typename Map>
  void put (Map *backing, tree key, tree value)
  {
    const auto &p = igcc_fold_mode;
    igcc_fold_row *row = p.limit ? position (key) : nullptr;
    if (p.check)
      {
        auto &s = igcc_fold_stats;
        ++s.stores;
        if (!row)
          ++s.spilled;
        else if (row->generation == generation)
          ++s.replaced;
        else
          {
            ++s.inserted;
            if (++occupied > s.peak)
              s.peak = occupied;
          }
      }
    if (row)
      *row = {key, value, generation};
    if (!row || p.check)
      backing->put (key, value);
  }
};

static igcc_fold_index igcc_fold_slots[3];
} // namespace
