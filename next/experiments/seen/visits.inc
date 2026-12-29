// SPDX-License-Identifier: GPL-3.0-or-later
// One private, non-escaping set per cp_fold_data. No removal or enumeration.
// See the pinned cp_walk_subtrees and walk_tree_1 bodies before changing this list.
namespace {
enum { igcc_terminal = 1, igcc_compact = 2 };
struct igcc_visit_mode { unsigned mask; bool count; };
struct igcc_visit_counts
{
  unsigned long long early, folded, adds, duplicates, grows, resets, sets;
};
static igcc_visit_counts igcc_visits;

static void
igcc_visit_stats ()
{
  fprintf (stderr, "igcc-visits %llu %llu %llu %llu %llu %llu %llu\n",
           igcc_visits.early, igcc_visits.folded, igcc_visits.adds,
           igcc_visits.duplicates, igcc_visits.grows, igcc_visits.resets,
           igcc_visits.sets);
}

static igcc_visit_mode
igcc_visit_config ()
{
  const char *mode = getenv ("IGCC_EXPERIMENT_SEEN");
  if (!mode || !*mode || !strcmp (mode, "normal"))
    return {0, false};
  if (!strcmp (mode, "leaves"))
    return {igcc_terminal, false};
  if (!strcmp (mode, "flat"))
    return {igcc_compact, false};
  if (!strcmp (mode, "both"))
    return {igcc_terminal | igcc_compact, false};
  if (!strcmp (mode, "count") && !atexit (igcc_visit_stats))
    return {igcc_terminal | igcc_compact, true};
  abort ();
}

static const igcc_visit_mode igcc_visit = igcc_visit_config ();

// IGCC_TERMINAL_PREDICATE

class igcc_compact_set
{
  // Shift a multiplicative hash to select the high bits. Only full pointer
  // equality can report a previous visit. No tagged bits and no tombstones.
  static constexpr unsigned bits = sizeof (unsigned long long) * CHAR_BIT;
  static constexpr size_t initial = 8;
  size_t size = initial;
  size_t used = 0;
  unsigned shift = bits - 3;
  tree local[initial] = {};
  tree *slots = local;

  tree *find (tree key)
  {
    unsigned long long mixed
      = reinterpret_cast<uintptr_t> (key) * 0x9e3779b97f4a7c15ULL;
    size_t pos = mixed >> shift;
    while (slots[pos] && slots[pos] != key)
      pos = (pos + 1) & (size - 1);
    return slots + pos;
  }

  void grow ()
  {
    if (size > SIZE_MAX / sizeof (tree) / 2 || !shift)
      xmalloc_failed (SIZE_MAX);
    tree *old = slots;
    size_t n = size;
    size *= 2;
    --shift;
    slots = XCNEWVEC (tree, size);
    for (size_t i = 0; i < n; ++i)
      if (old[i])
        *find (old[i]) = old[i];
    if (old != local)
      XDELETEVEC (old);
    if (igcc_visit.count)
      ++igcc_visits.grows;
  }

public:
  igcc_compact_set () = default;
  igcc_compact_set (const igcc_compact_set &) = delete;
  igcc_compact_set &operator= (const igcc_compact_set &) = delete;
  ~igcc_compact_set () { if (slots != local) XDELETEVEC (slots); }

  bool add (tree key)
  {
    gcc_checking_assert (key);
    tree *p = find (key);
    if (*p)
      return true;
    *p = key;
    if (++used >= size - size / 4)
      grow ();
    return false;
  }

  void empty ()
  {
    if (used)
      memset (slots, 0, size * sizeof (tree));
    used = 0;
  }
};

// In count mode the GCC set checks every answer from the proposed set.
// This extra work and the statistics stay out of timing runs.
class igcc_visit_set
{
  using stock_set = hash_set<tree>;
  union { stock_set stock; igcc_compact_set flat; };
  stock_set *reference = nullptr;
public:
  igcc_visit_set ()
  {
    if (igcc_visit.mask & igcc_compact)
      new (&flat) igcc_compact_set ();
    else
      new (&stock) stock_set ();
    if (igcc_visit.count)
      {
        ++igcc_visits.sets;
        reference = new stock_set ();
      }
  }
  igcc_visit_set (const igcc_visit_set &) = delete;
  igcc_visit_set &operator= (const igcc_visit_set &) = delete;
  ~igcc_visit_set ()
  {
    if (igcc_visit.mask & igcc_compact)
      flat.~igcc_compact_set ();
    else
      stock.~stock_set ();
    if (igcc_visit.count)
      delete reference;
  }
  bool add (tree key)
  {
    if (!(igcc_visit.mask & igcc_compact))
      return stock.add (key);
    bool hit = flat.add (key);
    if (igcc_visit.count)
      {
        if (!key || reference->add (key) != hit)
          abort ();
        ++igcc_visits.adds;
        igcc_visits.duplicates += hit;
      }
    return hit;
  }
  void empty ()
  {
    if (igcc_visit.mask & igcc_compact)
      flat.empty ();
    else
      stock.empty ();
    if (igcc_visit.count)
      {
        ++igcc_visits.resets;
        reference->empty ();
      }
  }
};
}
