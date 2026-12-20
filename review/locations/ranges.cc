// SPDX-License-Identifier: GPL-3.0-or-later
// Standalone libcpp test. This does not produce or read a PCH file.
#include "config.h"
#include "system.h"
#include "line-map.h"

void fancy_abort (const char *file, int line, const char *fn)
{
  fprintf (stderr, "%s at %s:%d\n", fn, file, line);
  exit (1);
}

#define check(expr) do { if (!(expr)) abort (); } while (0)

int main ()
{
  line_maps table = {};
  linemap_init (&table, 1);
  table.m_round_alloc_size = [] (size_t bytes) { return bytes; };
  table.default_range_bits = 5;
  linemap_add (&table, LC_ENTER, 0, "ranges.cc", 1);
  linemap_line_start (&table, 1, 128);
  location_t from = linemap_position_for_column (&table, 2);
  location_t to = linemap_position_for_column (&table, 9);
  location_t packed = table.make_location (from, from, to);
  check (!IS_ADHOC_LOC (packed) && table.get_finish (packed) == to);
  check (table.get_pure_location (packed) == from);

  // The two ranges have the same sum and therefore the same original hash.
  source_range ranges[] = {source_range::from_locations (from, to),
                           source_range::from_locations (from + 32, to - 32)};
  int payload[2] = {};
  const unsigned n = 131073;
  auto intern = [&] (line_maps &set, unsigned i) {
    return set.get_or_create_combined_loc (from, ranges[i & 1],
                                          &payload[(i >> 1) & 1], i >> 2);
  };
  for (unsigned i = 0; i < n; ++i)
    {
      check (intern (table, i) == (0x80000000u | i));
      check (intern (table, i / 2) == (0x80000000u | (i / 2)));
    }

  // Model an index rebuild after the backing array has moved.
  line_maps copy = {};
  auto &map = copy.m_location_adhoc_data_map;
  map.curr_loc = table.m_location_adhoc_data_map.curr_loc;
  map.allocated = table.m_location_adhoc_data_map.allocated;
  map.data = XNEWVEC (location_adhoc_data, map.allocated);
  memcpy (map.data, table.m_location_adhoc_data_map.data, n * sizeof (*map.data));
  rebuild_location_adhoc_htab (&copy);
  for (unsigned j = 0; j < n; ++j)
    {
      const unsigned i = n - 1 - j;
      location_t loc = intern (copy, i);
      check (loc == (0x80000000u | i) && loc == intern (table, i));
      check (get_location_from_adhoc_loc (&copy, loc) == from);
      check (get_data_from_adhoc_loc (&copy, loc) == &payload[(i >> 1) & 1]);
      check (get_discriminator_from_loc (&copy, loc) == (i >> 2));
      check (copy.get_start (loc) == ranges[i & 1].m_start);
      check (copy.get_finish (loc) == ranges[i & 1].m_finish);
    }
  check (map.curr_loc == n && table.m_location_adhoc_data_map.curr_loc == n);
  free (map.data);
  free (table.m_location_adhoc_data_map.data);
  free (table.info_ordinary.maps);
  printf ("%u locations verified\n", n);
}
