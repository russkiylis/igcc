// SPDX-License-Identifier: GPL-3.0-or-later
// Unit exercise for marks.inc, independent of the full GCC source tree.
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <new>
#include <type_traits>
#include <unordered_set>
#include <vector>

struct alignas (8) node { uint64_t value; };
using tree = node *;
static unsigned allocated, freed;
static bool inject;

template<class Key> struct hash_set
{
  std::unordered_set<Key> members;
  explicit hash_set (unsigned = 13) { ++allocated; }
  ~hash_set () { ++freed; }
  bool add (Key key) { return !members.insert (key).second != inject; }
};

struct mismatch {};
static void require (bool yes)
{
  if (!yes)
    std::abort ();
}

#ifdef IGCC_WALK_AUDIT
#define abort() throw mismatch{}
#endif
#include "marks.inc"
#ifdef IGCC_WALK_AUDIT
#undef abort
#endif

static_assert (!std::is_copy_constructible<igcc_walk_marks>::value, "local owner");
static_assert (!std::is_move_constructible<igcc_walk_marks>::value, "local address");
static node nodes[8192];

static unsigned bucket (tree key)
{
  unsigned n = unsigned ((uintptr_t) key >> 3);
  return (n ^ (n >> 8)) & 15;
}

static void first_slots ()
{
  igcc_walk_marks marks;
  tree by_bucket[16] = {};
  for (node &n : nodes)
    by_bucket[bucket (&n)] = &n;
  for (tree p : by_bucket)
    {
      require (p && !marks.add (p) && marks.add (p));
      require (!marks.spilled);
    }
  require (marks.mask == 0xffff);
  igcc_walk_marks nested;
  require (!nested.add (by_bucket[4]));
  require (marks.add (by_bucket[4]));
  require (!nested.spilled && !marks.spilled);
}

static void collision (unsigned index)
{
  igcc_walk_marks marks;
  std::vector<tree> matches;
  for (node &n : nodes)
    if (bucket (&n) == index)
      matches.push_back (&n);
  require (matches.size () >= 64);
  for (unsigned i = 0; i < 64; ++i)
    {
      require (!marks.add (matches[i]));
      require ((marks.spilled != nullptr) == (i >= 4));
      for (unsigned j = 0; j <= i; ++j)
        require (marks.add (matches[j]));
    }
}

static void random_keys ()
{
  uint32_t x = 0x1643ca5u;
  for (unsigned t = 0; t < 1000; ++t)
    {
      unsigned size = 1u << (t % 14);
      igcc_walk_marks marks;
      std::unordered_set<tree> control;
      for (unsigned i = 0; i < size * 2; ++i)
        {
          x ^= x << 13;
          x ^= x >> 17;
          x ^= x << 5;
          tree p = nodes + (x & (size - 1));
          require (marks.add (p) == !control.insert (p).second);
        }
    }
}

int main ()
{
  first_slots ();
#ifndef IGCC_WALK_AUDIT
  require (!allocated);
#else
  bool caught = false;
  try {
    igcc_walk_marks marks;
    inject = true;
    (void) marks.add (&nodes[0]);
  } catch (mismatch &) {
    caught = true;
  }
  inject = false;
  require (caught);
#endif
  for (unsigned i = 0; i < 16; ++i)
    collision (i);
  random_keys ();
  require (allocated == freed && freed >= 16);
}
