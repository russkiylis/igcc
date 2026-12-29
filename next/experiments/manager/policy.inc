// SPDX-License-Identifier: GPL-3.0-or-later
// One compiler image, two independent switches. Statistics in a separate invocation.
namespace {
enum { igcc_current = 1, igcc_masks = 2 };
struct igcc_manager_mode { unsigned mask; bool count; };
struct igcc_counts
{
  unsigned long long work, empty, passes, local, whole;
};
static igcc_counts igcc_n;

static void
igcc_manager_stats ()
{
  fprintf (stderr, "igcc-work %llu %llu %llu %llu %llu\n",
           igcc_n.work, igcc_n.empty, igcc_n.passes, igcc_n.local, igcc_n.whole);
}

static igcc_manager_mode
igcc_read_policy ()
{
  const char *mode = getenv ("IGCC_EXPERIMENT_MANAGER");
  if (!mode || !*mode || !strcmp (mode, "normal"))
    return {0, false};
  if (!strcmp (mode, "todo"))
    return {igcc_current, false};
  if (!strcmp (mode, "masks"))
    return {igcc_masks, false};
  if (!strcmp (mode, "both"))
    return {igcc_current | igcc_masks, false};
  if (!strcmp (mode, "count") && !atexit (igcc_manager_stats))
    return {igcc_current | igcc_masks, true};
  abort ();
}
static const igcc_manager_mode igcc_m = igcc_read_policy ();
}
