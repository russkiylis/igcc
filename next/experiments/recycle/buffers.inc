// SPDX-License-Identifier: GPL-3.0-or-later
// Only in an experimental process. Never cache tokens, macro expansions or locations.
// The existing _cpp_get_buff routine resets the cursor and checks capacity.
namespace {
enum igcc_site : unsigned { igcc_args = 1, igcc_context = 2 };
struct igcc_policy
{
  unsigned mask;
  bool trace;
};

static unsigned long long igcc_calls[3], igcc_returns[3];

static void
igcc_report ()
{
  fprintf (stderr, "igcc-recycle %llu %llu %llu %llu\n",
           igcc_calls[1], igcc_returns[1], igcc_calls[2], igcc_returns[2]);
}

static igcc_policy
igcc_control ()
{
  const char *s = getenv ("IGCC_EXPERIMENT_RECYCLE");
  if (!s || !*s)
    return {0, false};
  bool trace = strcmp (s, "count") == 0;
  if (trace && atexit (igcc_report))
    abort ();
  if (trace || strcmp (s, "both") == 0)
    return {3, trace};
  if (strcmp (s, "args") == 0)
    return {1, false};
  if (strcmp (s, "context") == 0)
    return {2, false};
  abort ();
}

static const igcc_policy igcc_buffers = igcc_control ();

static inline void
igcc_dispose (cpp_reader *reader, _cpp_buff *block, igcc_site site)
{
  // One short block only when the free list is empty. An existing
  // free list, an extended chain or a larger allocation is left alone.
  if (igcc_buffers.trace)
    ++igcc_calls[site];
  if ((igcc_buffers.mask & site) && !reader->free_buffs
      && !block->next && block->limit - block->base <= 8192)
    {
      if (igcc_buffers.trace)
        ++igcc_returns[site];
      _cpp_release_buff (reader, block);
    }
  else
    _cpp_free_buff (block);
}
}
