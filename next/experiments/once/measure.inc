// SPDX-License-Identifier: GPL-3.0-or-later
// Present only in the A/B binary. Counters run in a separate untimed mode.
static unsigned long long igcc_checks, igcc_full_visits, igcc_index_visits;
static unsigned long long igcc_imports, igcc_marks, igcc_late, igcc_postponed;

static void
igcc_report_once ()
{
  fprintf (stderr, "igcc-once %llu %llu %llu %llu %llu %llu %llu\n",
           igcc_checks, igcc_full_visits, igcc_index_visits, igcc_imports,
           igcc_marks, igcc_late, igcc_postponed);
}

static int
igcc_mode_once ()
{
  const char *mode = getenv ("IGCC_EXPERIMENT_ONCE");
  if (!mode)
    return 0;
  if (!strcmp (mode, "on"))
    return 1;
  if (!strcmp (mode, "check") && !atexit (igcc_report_once))
    return 2;
  abort ();
}

static const int igcc_once = igcc_mode_once ();

static void
igcc_compare_order (cpp_reader *r, bool import)
{
  ++igcc_checks;
  igcc_imports += import;
  _cpp_file *cursor = r->all_files;
  for (_cpp_file *it = r->all_files; it; it = it->next_file)
    {
      ++igcc_full_visits;
      if (!import && it != r->all_files && !it->once_only)
        continue;
      if (it != cursor)
        abort ();
      ++igcc_index_visits;
      cursor = import ? cursor->next_file : cursor->earlier_once;
    }
  if (cursor)
    abort ();
}
