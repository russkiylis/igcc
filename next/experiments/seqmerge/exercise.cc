// SPDX-License-Identifier: GPL-3.0-or-later
// Compare two merge functions. Real operand_equal_p costs are intentionally not modeled.
#include <algorithm>
#include <array>
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>

struct node { unsigned shape; };
using tree = node *;
struct tlist { tlist *next; tree expr; tree writer; };
static node nodes[64];
static tlist pool[96];
static unsigned used;

static tlist *new_tlist (tlist *next, tree x, tree writer)
{
  if (used == std::size (pool)) std::abort ();
  pool[used] = tlist {next, x, writer};
  return &pool[used++];
}

#ifdef AUDIT
static unsigned comparisons[4608], calls;
#endif
static bool candidate_equal_p (tree x, tree y)
{
#ifdef AUDIT
  if (calls == std::size (comparisons)) std::abort ();
  comparisons[calls++] = unsigned (x - nodes) * 64 + unsigned (y - nodes);
#endif
  return x == y || x->shape == y->shape;
}

namespace control {
#include "original.inc"
}
namespace trial {
#include "selected.inc"
}

using merge = void (*) (tlist **, tlist *, int);
static void build (tlist **head, unsigned count, unsigned x)
{
  *head = nullptr;
  while (count--)
    {
      x = x * 1664525u + 1013904223u;
      *head = new_tlist (*head, nodes + ((x >> 20) & 63),
                         (x & 4) ? nullptr : nodes + ((x >> 8) & 63));
    }
}

#ifdef AUDIT
struct trace {
  std::array<tlist, 96> items;
  unsigned size, count;
  tlist *first;
  std::array<unsigned, 4608> pairs;
};

static trace run (merge fn, unsigned a, unsigned b, unsigned seed, int copy)
{
  calls = used = 0;
  tlist *to, *add;
  build (&to, a, seed);
  build (&add, b, seed ^ 0xa5a5a5a5);
  fn (&to, add, copy);
  trace t{};
  t.size = used;
  t.count = calls;
  t.first = to;
  std::copy_n (pool, used, t.items.begin ());
  std::copy_n (comparisons, calls, t.pairs.begin ());
  return t;
}
int main ()
{
  unsigned cases = 0;
  for (unsigned kinds : {1u, 4u, 61u, 64u})
    {
      for (unsigned i = 0; i < 64; ++i) nodes[i].shape = i % kinds;
      for (unsigned a = 0; a <= 32; ++a)
        for (unsigned b = 0; b <= 32; ++b)
          for (unsigned k = 0; k < 16; ++k)
            {
              auto x = run (control::merge_tlist, a, b, k / 2, k % 2);
              auto y = run (trial::merge_tlist, a, b, k / 2, k % 2);
              if (x.size != y.size || x.first != y.first || x.count != y.count
                  || !std::equal (x.pairs.begin (), x.pairs.begin () + x.count, y.pairs.begin ()))
                std::abort ();
              for (unsigned i = 0; i < x.size; ++i)
                {
                  const auto &p = x.items[i], &q = y.items[i];
                  if (p.next != q.next || p.expr != q.expr || p.writer != q.writer)
                    std::abort ();
                }
              ++cases;
            }
    }
  std::printf ("equal traces %u\n", cases);
}
#else
// Reuse the destination after it reaches a fixed point. The copied nodes are discarded.
static volatile unsigned sink;
static double timed (merge fn, unsigned n)
{
  using clock = std::chrono::steady_clock;
  tlist *to, *add;
  used = 0;
  build (&to, 16, 20);
  build (&add, n, 3);
  auto *tail = pool;
  unsigned mark = used;
  const unsigned iters = 2000000 / (1 + n);
  // Settle writers before timing and warm the exact branch to be measured.
  fn (&to, add, 1);
  used = mark;
  tail->next = nullptr;
  auto start = clock::now ();
  unsigned sum = 0;
  for (unsigned i = 0; i < iters; ++i)
    {
      fn (&to, add, 1);
      sum += used;
      used = mark;
      tail->next = nullptr;
    }
  sink = sum;
  return std::chrono::duration<double, std::nano> (clock::now () - start).count () / iters;
}

int main ()
{
  for (unsigned i = 0; i < 64; ++i) nodes[i].shape = i % 53;
  for (unsigned n : {0u, 1u, 2u, 8u, 16u})
    {
      for (unsigned i = 0; i < 6; ++i)
        {
          merge f[] = {control::merge_tlist, trial::merge_tlist};
          double ns[2];
          for (unsigned j : {i%2, 1-i%2}) ns[j] = timed (f[j], n);
          std::printf ("%u %u %.3f %.3f\n", n, i, ns[0], ns[1]);
        }
    }
}
#endif
