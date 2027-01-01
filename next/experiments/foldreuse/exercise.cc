// SPDX-License-Identifier: GPL-3.0-or-later
// Stand-alone model for the table and walk lifetimes, independent of GCC.
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <new>
#include <unordered_map>
#include <unordered_set>

#define gcc_checking_assert(expr) assert (expr)
struct node { unsigned payload[4]; };
using tree = node *;

template<class T, bool Lazy = false>
struct hash_set
{
  std::unordered_set<T> values;
  bool add (T key) { return !values.insert (key).second; }
  void empty () { values.clear (); }
};

template<class K, class V>
struct hash_map
{
  std::unordered_map<K, V> values;
  explicit hash_map (unsigned n) : values (n) {}
  V *get (K key)
  {
    auto it = values.find (key);
    return it == values.end () ? nullptr : &it->second;
  }
  void put (K key, V value) { values[key] = value; }
  void empty () { values.clear (); }
};

#include "candidate.inc"

static node arena[16384];

// Choose keys through read-only probes. This exercises a single full row
// independently of address randomization and of the exact hash formula.
static void
exercise_recursive_fill (hash_map<tree, tree> *back)
{
  auto &cache = igcc_caches[0];
  constexpr unsigned groups = sizeof cache.counts / sizeof cache.counts[0];
  constexpr unsigned probes = igcc_cache::width + 2;
  static tree keys[groups][probes];
  unsigned count[groups] = {};
  tree *row = nullptr;
  for (auto &key : arena)
    {
      bool hit;
      auto *slot = cache.find<false> (&key, hit);
      assert (slot && !hit);
      unsigned index = (slot - cache.slots) / igcc_cache::width;
      keys[index][count[index]++] = &key;
      if (count[index] == probes)
        {
          row = keys[index];
          break;
        }
    }
  assert (row && !cache.dirty);
  const unsigned width = igcc_cache::width;
  // A parent misses, then the inner fold fills the row and stores the
  // parent's key in the backing map. The parent must probe again.
  assert (!cache.get (back, row[width]));
  for (unsigned i = 0; i <= width; ++i)
    cache.put (back, row[i], row[i]);
  assert (back->values.size () == (igcc_active ? 1 : width + 1));
  assert (!cache.get (back, row[width + 1]));
  cache.put (back, row[width], row[0]);
  assert (*back->get (row[width]) == row[0]);
  assert (*cache.get (back, row[width]) == row[0]);
  for (unsigned i = 0; i < width; ++i)
    assert (*cache.get (back, row[i]) == row[i]);
  // A recursive reset between a miss and the corresponding store must
  // also be visible. Reuse the same key addresses after the reset.
  cache.reset ();
  back->empty ();
  cache.put (back, row[width + 1], nullptr);
  for (unsigned i = 0; i <= width; ++i)
    assert (!cache.get (back, row[i]));
  assert (*cache.get (back, row[width + 1]) == nullptr);
  assert (back->values.size () == (igcc_active ? 0 : 1));
  cache.reset ();
  back->empty ();
}

int
main ()
{
  using map = hash_map<tree, tree>;
  map first (101), second (101), third (101);
  map *back[] = {&first, &second, &third};
  for (auto &cache : igcc_caches)
    cache.reset ();
  exercise_recursive_fill (back[0]);
  for (unsigned round = 0; round < 6; ++round)
    {
      igcc_walk_set outer;
      for (unsigned i = 0; i < 16384; ++i)
        {
          tree key = &arena[(i * 17 + round) & 16383];
          assert (!outer.add (key));
          for (unsigned d = 0; d != 3; ++d)
            {
              tree value = &arena[(i + d) & 16383];
              auto &cache = igcc_caches[d];
              assert (!cache.get (back[d], key));
              cache.put (back[d], key, value);
              assert (*cache.get (back[d], key) == value);
            }
        }
      {
        igcc_walk_set nested;
        for (unsigned i = 0; i < 16384; ++i)
          {
            assert (!nested.add (arena + i));
            assert (outer.add (arena + i));
            assert (nested.add (arena + i));
          }
        nested.empty ();
        assert (!nested.add (arena));
        assert (outer.add (arena));
      }
      outer.empty ();
      for (unsigned i = 0; i < 16384; ++i)
        {
          tree key = &arena[(i * 17 + round) & 16383];
          assert (!outer.add (key));
          for (unsigned d = 0; d != 3; ++d)
            {
              auto &cache = igcc_caches[d];
              assert (*cache.get (back[d], key) == &arena[(i + d) & 16383]);
              cache.put (back[d], key, key);
              assert (*cache.get (back[d], key) == key);
              cache.put (back[d], key, nullptr);
              assert (*cache.get (back[d], key) == nullptr);
            }
        }
      for (unsigned d = 0; d != 3; ++d)
        {
          auto &cache = igcc_caches[d];
          cache.reset ();
          back[d]->empty ();
          assert (!cache.get (back[d], arena));
          if (d < 2)
            assert (igcc_caches[d + 1].get (back[d + 1], arena));
        }
    }
#ifdef IGCC_FOLDREUSE_AUDIT
  // Each map holds at most 4,096 of 16,384 distinct keys, the outer set
  // holds at most 2,048. Count every pass, update and duplicate probe.
  assert (igcc_stats.spilled_gets >= 6 * 3 * 5 * (16384 - 4096));
  assert (igcc_stats.spilled_puts >= 6 * 3 * 3 * (16384 - 4096));
  assert (igcc_stats.spilled_visits >= 6 * 3 * (16384 - 2048));
  assert (igcc_stats.nested == 6);
  for (auto &cache : igcc_caches)
    delete cache.reference;
#endif
}
