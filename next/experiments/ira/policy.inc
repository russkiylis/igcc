// SPDX-License-Identifier: GPL-3.0-or-later
// Laboratory switches only. Counters and cache cross-checks are untimed.
namespace {
enum { igcc_empty = 1, igcc_sets = 2, igcc_short = 4, igcc_nogain = 8 };
struct igcc_cost_policy { unsigned mask; bool count; };
struct igcc_cost_counts {
  unsigned long long contexts, scans, operands, pseudos, empty, alternatives;
  unsigned long long restricted, saved;
  unsigned long long snapshots, copied, unused, lists, blank, skipped_blocks;
};
static igcc_cost_counts igcc_ira_stats;

static void
igcc_ira_print ()
{
  const igcc_cost_counts &c = igcc_ira_stats;
  fprintf (stderr, "igcc-ira %llu %llu %llu %llu %llu %llu %llu %llu"
           " %llu %llu %llu %llu %llu %llu\n",
           c.contexts, c.scans, c.operands, c.pseudos, c.empty, c.alternatives,
           c.restricted, c.saved, c.snapshots, c.copied, c.unused,
           c.lists, c.blank, c.skipped_blocks);
}

static igcc_cost_policy
igcc_cost_config ()
{
  const char *s = getenv ("IGCC_EXPERIMENT_IRA");
  if (!s || !*s || !strcmp (s, "normal"))
    return {0, false};
  if (!strcmp (s, "empty"))
    return {igcc_empty, false};
  if (!strcmp (s, "sets"))
    return {igcc_sets, false};
  if (!strcmp (s, "both"))
    return {igcc_empty | igcc_sets, false};
  if (!strcmp (s, "short"))
    return {igcc_short, false};
  if (!strcmp (s, "nogain"))
    return {igcc_nogain, false};
  if (!strcmp (s, "trim"))
    return {igcc_short | igcc_nogain, false};
  if (!strcmp (s, "count") && !atexit (igcc_ira_print))
    return {igcc_empty | igcc_sets | igcc_short | igcc_nogain, true};
  abort ();
}

static const igcc_cost_policy igcc_ira = igcc_cost_config ();

struct igcc_restriction {
  cost_classes_t full;
  machine_mode mode;
  HARD_REG_SET allowed;
  HARD_REG_SET reserved;
  cost_classes_t result;
};
// The referenced classes belong to one IRA table. Only entries with
// a bit in igcc_live may be read. Forget them before deleting the table.
static igcc_restriction igcc_last[32];
static unsigned igcc_live;
}
