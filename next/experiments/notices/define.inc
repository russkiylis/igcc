// SPDX-License-Identifier: GPL-3.0-or-later
// The name token at #define has a source *range*. A later redefinition
// prints the original range, even though the warning refers to a new token.
static bool
igcc_guard_range (cpp_reader *r, cpp_macro *macro, size_t before, size_t after)
{
  if (before == after)
    return true;
  if (!macro || before < 3 || after < 3 || before > 63 || after > 63)
    return false;
  line_maps *maps = r->line_table;
  location_t name = macro->line;
  location_t start = maps->get_pure_location (name);
  if (start < RESERVED_LOCATION_COUNT
      || linemap_location_from_macro_expansion_p (maps, start))
    return false;
  const auto previous = maps->get_range_from_loc (name);
  const auto old_end = linemap_position_for_loc_and_offset (maps, start, before - 1);
  if (previous.m_start != start || previous.m_finish != old_end || old_end == start)
    return false;
  const auto last = linemap_position_for_loc_and_offset (maps, start, after - 1);
  if (last == start)
    return false;
  const auto updated = maps->make_location (start, start, last);
  const auto range = maps->get_range_from_loc (updated);
  if (range.m_start != start || range.m_finish != last
      || maps->get_pure_location (updated) != start)
    return false;
  macro->line = updated;
  return true;
}
