// SPDX-License-Identifier: GPL-3.0-or-later
// A single cc1plus process, with the original table as the sole owner.
// Cache exact spellings of short, already-present identifiers. No misses,
// macro definitions, argument values or validity decisions are cached.
namespace {
struct igcc_id_counts
{
  unsigned long long eligible, absent, found, hits, occupied, equal_tag;
  unsigned long long avoided_hops, hops, compares, expansions, retired;
};
static igcc_id_counts igcc_ids;

static void
igcc_id_print ()
{
  const auto &v = igcc_ids;
  fprintf (stderr, "igcc-ids %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu\n",
           v.eligible, v.absent, v.found, v.hits, v.occupied, v.equal_tag,
           v.avoided_hops, v.hops, v.compares, v.expansions, v.retired);
}

struct igcc_id_policy
{
  unsigned slots;
  bool verify;
};

static igcc_id_policy
igcc_id_select ()
{
  const char *s = getenv ("IGCC_EXPERIMENT_IDENTIFIERS");
  if (!s || !*s || !strcmp (s, "normal"))
    return {0, false};
  if (!strcmp (s, "small"))
    return {256, false};
  if (!strcmp (s, "medium"))
    return {2048, false};
  if (!strcmp (s, "large"))
    return {8192, false};
  if (!strcmp (s, "count") && !atexit (igcc_id_print))
    return {2048, true};
  abort ();
}

struct igcc_id_slot
{
  hashnode node;
  unsigned hash, length, hops;
  unsigned char key[12];
};

static const igcc_id_policy igcc_id_mode = igcc_id_select ();
static igcc_id_slot igcc_id_data[8192];
static cpp_hash_table *igcc_id_owner;

static void
igcc_id_open (cpp_hash_table *table, unsigned order)
{
  // GCC's main identifier pool starts at 2^14. Exclude the secondary
  // spelling pool and all other concurrent tables.
  if (order == 14 && igcc_id_mode.slots && !igcc_id_owner)
    {
      memset (igcc_id_data, 0, igcc_id_mode.slots * sizeof (igcc_id_slot));
      igcc_id_owner = table;
    }
}

static void
igcc_id_reset (cpp_hash_table *table, bool retire)
{
  if (igcc_id_owner != table)
    return;
  // Rehashing can change probe distances. A purge or restore might free
  // nodes, so disable the front table for the remaining lifetime of TABLE.
  if (igcc_id_mode.verify)
    ++(retire ? igcc_ids.retired : igcc_ids.expansions);
  memset (igcc_id_data, 0, igcc_id_mode.slots * sizeof (igcc_id_slot));
  if (retire)
    igcc_id_owner = nullptr;
}

struct igcc_id_probe
{
  cpp_hash_table *table;
  const unsigned char *str;
  size_t len;
  unsigned hash, start;
  igcc_id_slot *slot;
  bool matched;

  igcc_id_probe (cpp_hash_table *t, const unsigned char *s, size_t n, unsigned h)
    : table (t), str (s), len (n), hash (h), start (0), slot (nullptr), matched (false)
  {
    if (t != igcc_id_owner || !n || n > sizeof (igcc_id_slot::key))
      return;

    start = t->collisions;
    slot = &igcc_id_data[(h ^ (h >> 16)) & (igcc_id_mode.slots - 1)];
    bool tag = slot->node && slot->hash == h && slot->length == n;
    matched = tag && !memcmp (slot->key, s, n);
    if (igcc_id_mode.verify)
      {
        ++igcc_ids.eligible;
        igcc_ids.occupied += (slot->node != nullptr);
        igcc_ids.equal_tag += tag;
        igcc_ids.compares += tag ? n : 0;
      }
  }

  hashnode cached ()
  {
    if (!matched || igcc_id_mode.verify)
      return nullptr;
    // searches was updated by ht_lookup_with_hash. Preserve even the
    // collision statistics that its original search would have accumulated.
    table->collisions += slot->hops;
    return slot->node;
  }

  hashnode found (hashnode node)
  {
    if (!slot)
      return node;
    unsigned hops = table->collisions - start;
    if (igcc_id_mode.verify)
      {
        ++igcc_ids.found;
        igcc_ids.hops += hops;
        if (matched)
          {
            if (slot->node != node || slot->hops != hops)
              abort ();
            ++igcc_ids.hits;
            igcc_ids.avoided_hops += hops;
          }
      }
    // Only existing entries are recorded. An insertion can occupy a
    // previously deleted slot and take a different number of probes.
    if (!matched)
      {
        slot->node = node;
        slot->length = len;
        slot->hash = hash;
        slot->hops = hops;
        memcpy (slot->key, str, len);
      }
    return node;
  }

  void absent ()
  {
    if (slot && igcc_id_mode.verify)
      {
        if (matched)
          abort ();
        ++igcc_ids.absent;
      }
  }
};
} // namespace
