// SPDX-License-Identifier: GPL-3.0-or-later
// The fold maps and a single outer walk may keep a bounded first level.
// Only whole-table resets are possible. No deletion, resizing or eviction.
namespace {

// IGCC_FOLDREUSE_SELECTOR

#ifdef IGCC_FOLDREUSE_AUDIT
static struct igcc_totals
{
  unsigned long long gets, hits, spilled_gets, puts, spilled_puts, resets;
  unsigned long long walks, nested, visits, duplicates, spilled_visits;
  ~igcc_totals ()
  {
    fprintf (stderr, "igcc-foldreuse-audit %llu %llu %llu %llu %llu %llu"
             " %llu %llu %llu %llu %llu\n",
             gets, hits, spilled_gets, puts, spilled_puts, resets,
             walks, nested, visits, duplicates, spilled_visits);
  }
} igcc_stats;
#endif

struct igcc_key { tree key; };
struct igcc_pair { tree key; tree value; };

template <class Item, unsigned N>
struct igcc_rows
{
  static constexpr unsigned width = 4;
  static_assert (N >= width && !(N & (N - 1)), "invalid table size");
  alignas (64) Item slots[N];
  unsigned char counts[N / width];
  bool dirty;

  // Stale pointer bytes must not be read after a reset. The counts are
  // the sole validity marks. A miss in an empty index does not dirty it.
  void reset ()
  {
    if (dirty)
      {
        memset (counts, 0, sizeof counts);
        dirty = false;
      }
  }

  // Null means the bucket is full and this key must use the backing table.
  // A read miss in a non-full bucket returns a slot that must not be read.
  template<bool add>
  Item *find (tree key, bool &hit)
  {
    uintptr_t addr = reinterpret_cast<uintptr_t> (key);
    unsigned bucket = unsigned ((addr >> 4) ^ (addr >> 13)) & (N / width - 1);
    Item *row = slots + bucket * width;
    unsigned char n = counts[bucket];
    for (unsigned j = 0; j != n; ++j)
      if (row[j].key == key)
        {
          hit = true;
          return row + j;
        }
    hit = false;
    if (n == width)
      return nullptr;
    if (add)
      {
        dirty = true;
        row[n].key = key;
        ++counts[bucket];
      }
    return row + n;
  }
};

// Keep the outer walk alive across recursive entries. A nested walk owns
// an ordinary GCC set. A second pass of the outer walk starts afresh.
static igcc_rows<igcc_key, 2048> igcc_walk;
static bool igcc_busy;

class igcc_walk_set
{
  using stock_set = hash_set<tree>;
  using lazy_set = hash_set<tree, true>;
  union { stock_set stock; lazy_set rest; };
  bool outer;
#ifdef IGCC_FOLDREUSE_AUDIT
  stock_set reference;
#endif

  bool insert (tree key)
  {
    if (!outer)
      return stock.add (key);
    bool hit;
    if (igcc_walk.find<true> (key, hit))
      return hit;
#ifdef IGCC_FOLDREUSE_AUDIT
    ++igcc_stats.spilled_visits;
#endif
    return rest.add (key);
  }

public:
  igcc_walk_set () : outer (igcc_active && !igcc_busy)
  {
    if (outer)
      {
        new (&rest) lazy_set ();
        igcc_busy = true;
        igcc_walk.reset ();
      }
    else
      new (&stock) stock_set ();
#ifdef IGCC_FOLDREUSE_AUDIT
    ++igcc_stats.walks;
    igcc_stats.nested += !outer;
#endif
  }
  igcc_walk_set (const igcc_walk_set &) = delete;
  igcc_walk_set &operator= (const igcc_walk_set &) = delete;
  ~igcc_walk_set ()
  {
    if (outer)
      {
        rest.~lazy_set ();
        igcc_busy = false;
      }
    else
      stock.~stock_set ();
  }

  bool add (tree key)
  {
    gcc_checking_assert (key);
    bool hit = insert (key);
#ifdef IGCC_FOLDREUSE_AUDIT
    if (reference.add (key) != hit)
      abort ();
    ++igcc_stats.visits;
    igcc_stats.duplicates += hit;
#endif
    return hit;
  }

  void empty ()
  {
    if (outer)
      {
        igcc_walk.reset ();
        rest.empty ();
      }
    else
      stock.empty ();
#ifdef IGCC_FOLDREUSE_AUDIT
    reference.empty ();
#endif
  }
};

struct igcc_cache : igcc_rows<igcc_pair, 4096>
{
  using data = hash_map<tree, tree>;
#ifdef IGCC_FOLDREUSE_AUDIT
  data *reference;
#endif
  void reset ()
  {
    igcc_rows<igcc_pair, 4096>::reset ();
#ifdef IGCC_FOLDREUSE_AUDIT
    if (!reference)
      reference = new data (101);
    else
      reference->empty ();
    ++igcc_stats.resets;
#endif
  }

  tree *get (data *other, tree key)
  {
    if (!igcc_active)
      return other->get (key);
    bool hit;
    igcc_pair *pair = find<false> (key, hit);
    tree *answer = pair ? (hit ? &pair->value : nullptr) : other->get (key);
#ifdef IGCC_FOLDREUSE_AUDIT
    tree *expected = reference->get (key);
    if (!!answer != !!expected || (answer && *answer != *expected))
      abort ();
    ++igcc_stats.gets;
    igcc_stats.hits += answer != nullptr;
    igcc_stats.spilled_gets += pair == nullptr;
#endif
    return answer;
  }

  // Probe again on insertion. A recursive fold may have filled this
  // bucket, replaced an existing value or cleared the entire cache.
  void put (data *other, tree key, tree value)
  {
    bool hit;
    igcc_pair *pair = igcc_active ? find<true> (key, hit) : nullptr;
    if (pair)
      pair->value = value;
    else
      other->put (key, value);
#ifdef IGCC_FOLDREUSE_AUDIT
    reference->put (key, value);
    ++igcc_stats.puts;
    igcc_stats.spilled_puts += pair == nullptr;
#endif
  }
};

static igcc_cache igcc_caches[3];
} // namespace
