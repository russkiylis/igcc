// SPDX-License-Identifier: GPL-3.0-or-later
// The private trace can contain local paths. NUL separates records even
// for unexpected file names. Never copy this file into a public report.
namespace {
struct igcc_lookup_log
{
  FILE *stream = nullptr;
  unsigned long count = 0;

  igcc_lookup_log ()
  {
    const char *p = getenv ("IGCC_EXPERIMENT_SEARCH");
    if (p && *p)
      {
        stream = fopen (p, "wx");
        if (stream)
          fprintf (stream, "lookups 1%c", 0);
      }
  }

  void add (char kind, const char *path)
  {
    if (stream)
      {
        fprintf (stream, "%c%s%c", kind, path, 0);
        ++count;
      }
  }

  ~igcc_lookup_log ()
  {
    if (stream)
      {
        if (!ferror (stream))
          fprintf (stream, "end %lu%c", count, 0);
        fclose (stream);
      }
  }
};
}

void
igcc_trace_search (char kind, const char *path)
{
  int saved = errno;
  static igcc_lookup_log log;
  log.add (kind, path ? path : "");
  errno = saved;
}
