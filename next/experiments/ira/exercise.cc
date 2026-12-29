// SPDX-License-Identifier: GPL-3.0-or-later
// Exercise the exact history lookup from memo.inc with register sets wider
// than one machine word and a controlled stand-in for GCC's class table.
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <initializer_list>

struct alignas (16) classes { unsigned label; };
using cost_classes_t = classes *;
enum machine_mode : unsigned { a, b, c = 32 };
struct HARD_REG_SET {
  uint64_t low, high;
  bool operator== (const HARD_REG_SET &other) const
  {
    return low == other.low && high == other.high;
  }
};
using const_hard_reg_set = const HARD_REG_SET &;
static HARD_REG_SET ira_no_alloc_regs;
static classes source[33], answers[512];
static unsigned calls;
#include "policy.inc"

static cost_classes_t
expected (cost_classes_t p, machine_mode mode, const_hard_reg_set regs)
{
  unsigned key = p->label * 16 + (mode == a ? 0 : mode == b ? 4 : 8);
  key += regs.low + 2 * regs.high + 7 * ira_no_alloc_regs.low + 11 * ira_no_alloc_regs.high;
  assert (key < 512);
  return &answers[key];
}

static cost_classes_t
restrict_cost_classes (cost_classes_t p, machine_mode mode, const_hard_reg_set regs)
{
  ++calls;
  return expected (p, mode, regs);
}
#include "memo.inc"

int main ()
{
  source[0].label = 1;
  source[32].label = 2;
  for (unsigned epoch = 0; epoch < 200; ++epoch)
    {
      // The pointer at slot zero is reused by the next logical table.
      source[0].label = 1 + epoch % 2;
      igcc_live = 0;
      unsigned before = calls;
      for (unsigned j = 0; j < 2; ++j)
        {
          HARD_REG_SET regs = {1,1};
          for (auto *p : {&source[0], &source[32]})
            for (machine_mode mode : {a, c, b})
              for (unsigned v = 0; v != 4; ++v)
                {
                  ira_no_alloc_regs = {v & 1u, v >> 1};
                  for (unsigned mask = 0; mask != 4; ++mask)
                    {
                      regs = {mask & 1u, mask >> 1};
                      auto want = expected (p, mode, regs);
                      for (unsigned repeat = 0; repeat < 5; ++repeat)
                        if (igcc_restrict (p, mode, regs) != want)
                          return 1;
                    }
                }
        }
      unsigned expected_calls = ((igcc_ira.mask & igcc_sets) && !igcc_ira.count) ? 192 : 960;
      if (calls - before != expected_calls)
        return 2;
      // At the next epoch repeat the same pointer/mode/sets with a changed table.
      ira_no_alloc_regs = {0, 0};
      if (igcc_restrict (source, a, {0,0}) != expected (source, a, {0,0}))
        return 3;
    }
  puts ("IRA lookup checks passed");
}
