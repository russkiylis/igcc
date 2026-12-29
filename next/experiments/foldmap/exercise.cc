// SPDX-License-Identifier: GPL-3.0-or-later
#include <cassert>
#include <climits>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <unordered_map>
#include <vector>

struct alignas(16) Node { unsigned n; };
using tree = Node *;
#include "slots.inc"

struct Backing
{
  std::unordered_map<tree,tree> elements;

  tree *get (tree x)
  {
    auto it = elements.find (x);
    return it == elements.end () ? nullptr : &it->second;
  }
  void put (tree x, tree y) { elements[x] = y; }
};

int main ()
{
  std::vector<Node> arena (70000);
  Backing backing[3], expected[3];
  for (auto &map : igcc_fold_slots)
    map.reset (true);

  auto check = [&] (int kind, tree key)
    {
      tree *a = igcc_fold_slots[kind].get (&backing[kind], key);
      tree *b = expected[kind].get (key);
      assert (!!a == !!b && (!a || *a == *b));
    };
  auto put = [&] (int kind, tree key, tree value)
    {
      igcc_fold_slots[kind].put (&backing[kind], key, value);
      expected[kind].put (key, value);
      check (kind, key);
    };
  // More keys than the largest table. Changing the result for a key
  // already in the secondary table must continue to use the same store.
  for (int round = 0; round < 4; ++round)
    {
      for (unsigned i = 1; i <= 30000; ++i)
        {
          int kind = i % 3;
          tree key = &arena[i];
          check (kind, key);
          check ((kind + 1) % 3, key);
          put (kind, key, &arena[i + 1]);
          if (i % 5 == 0)
            put (kind, key, key);
          if (i % 19 == 0)
            put (kind, key, nullptr);
        }
      for (unsigned i = 1; i <= 30000; ++i)
        for (int kind = 0; kind < 3; ++kind)
          check (kind, &arena[i]);
      for (int kind = 0; kind < 3; ++kind)
        {
          assert (!backing[kind].elements.empty ());
          backing[kind].elements.clear ();
          expected[kind].elements.clear ();
          if (round == 0)
            igcc_fold_slots[kind].generation = UINT_MAX;
          // Exercise explicit clearing and GGC losing a deletable root.
          igcc_fold_slots[kind].reset (round % 2);
          for (unsigned i = 1; i <= 30000; ++i)
            check (kind, &arena[i]);
        }
    }
  puts ("three maps, overflow, repeated stores, clear, recreation, wrap");
}
