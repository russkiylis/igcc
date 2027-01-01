// SPDX-License-Identifier: GPL-3.0-or-later
// A standalone test for the page-local transition in slot.inc. Keep the
// bitmap physically large enough for all tests, including the sentry word.
#include <cassert>
#include <climits>
#include <cstddef>
#include <cstdio>
#include <cstring>

#define NUM_SIZE_LOOKUP 512
#define HOST_BITS_PER_LONG (CHAR_BIT * sizeof (unsigned long))
#define OBJECT_SIZE(order) sizes[order]

struct page_entry
{
  char *page;
  unsigned short num_free_objects;
  unsigned short next_bit_hint;
  unsigned long in_use_p[8];
};

static const size_t sizes[] = {8, 32, 40, 168, 512};
static unsigned char size_lookup[NUM_SIZE_LOOKUP];
static struct
{
  page_entry *pages[5];
  size_t allocated;
} G;
static size_t timevar_ggc_mem_total;

#include "variants.inc"

static void
finalizer (void *)
{
  assert (false);
}

static unsigned long
mask (unsigned i)
{
  return 1UL << (i % HOST_BITS_PER_LONG);
}

static bool
used (const page_entry &entry, unsigned i)
{
  return (entry.in_use_p[i / HOST_BITS_PER_LONG] & mask (i)) != 0;
}

static void
mark (page_entry &entry, unsigned i)
{
  entry.in_use_p[i / HOST_BITS_PER_LONG] |= mask (i);
}

using allocator = void *(*)(size_t, void (*)(void *));
static unsigned long checks, successes;

static void
exercise (allocator operation, bool enabled)
{
  static char bytes[193 * 512];
  const unsigned limits[] = {1, 2, 3, 31, 32, 33, 63, 64, 65, 127, 128, 129, 193};
  const size_t requests[] = {0, 1, 7, 8, 17, 32, 39, 40, 137, 168, 511, 512, 4096};
  for (size_t size : requests)
    for (unsigned count : limits)
      for (unsigned pattern = 0; pattern < 4; ++pattern)
        {
          const unsigned order = size >= 512 ? 4 : size_lookup[size];
          page_entry initial = {};
          initial.page = bytes;
          mark (initial, count);
          for (unsigned i = 0; i < count; ++i)
            if ((pattern == 1 && i % 3 == 1) || (pattern == 2 && i + 1 < count)
                || pattern == 3)
              mark (initial, i);
            else
              ++initial.num_free_objects;
          for (unsigned hint = 0; hint <= count; ++hint)
            for (unsigned kind = 0; kind < 3; ++kind)
              {
                page_entry actual = initial;
                actual.next_bit_hint = hint;
                page_entry expected = actual;
                G.pages[order] = kind == 1 ? nullptr : &actual;
                G.allocated = 12345;
                timevar_ggc_mem_total = 67890;
                const bool hit = enabled && size < 512 && kind == 0
                                 && expected.num_free_objects > 1 && !used (initial, hint);
                if (hit)
                  {
                    ++expected.next_bit_hint;
                    --expected.num_free_objects;
                    mark (expected, hint);
                    ++successes;
                  }
                void *got = operation (size, kind == 2 ? finalizer : nullptr);
                size_t charged = hit ? sizes[order] : 0;
                assert (got == (hit ? bytes + hint * charged : nullptr));
                assert (actual.page == bytes);
                assert (actual.next_bit_hint == expected.next_bit_hint);
                assert (actual.num_free_objects == expected.num_free_objects);
                assert (!memcmp (actual.in_use_p, expected.in_use_p, sizeof actual.in_use_p));
                assert (G.pages[order] == (kind == 1 ? nullptr : &actual));
                assert (G.allocated == 12345 + charged);
                assert (timevar_ggc_mem_total == 67890 + charged);
                G.pages[order] = nullptr;
                ++checks;
              }
        }
}

int
main ()
{
  for (unsigned i = 0; i < NUM_SIZE_LOOKUP; ++i)
    while (sizes[size_lookup[i]] < i)
      ++size_lookup[i];
  exercise (normal, true);
  exercise (debug2, true);
  exercise (debug3, false);
  exercise (stats, false);
  exercise (poisoned, false);
  exercise (always_collect, false);
  exercise (annotations, false);
  exercise (checking, false);
  assert (successes > 0);
  using clearing = void (*)(void *, size_t);
  clearing methods[] = {clear_plain, clear_exact, clear_grouped};
  unsigned ranges = 0;
  for (clearing clear : methods)
    for (size_t size = 0; size <= 2048; ++size)
      for (size_t offset = 0; offset <= 15; ++offset)
        {
          unsigned char bytes[2048 + 16 + 16];
          unsigned char expected[sizeof bytes];
          memset (bytes, 0xa5, sizeof bytes);
          memset (expected, 0xa5, sizeof expected);
          memset (expected + 8 + offset, 0, size);
          clear (bytes + 8 + offset, size);
          assert (!memcmp (expected, bytes, sizeof bytes));
          ++ranges;
        }
  printf ("slot checks %lu, hits %lu, clear ranges %u\n", checks, successes, ranges);
}
