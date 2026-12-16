// Standalone client for GCC 14 libcpp. Used only by the native experiment.
#include <time.h>
#include "config.h"
#include "system.h"
#include "cpplib.h"
#include "internal.h"

extern unsigned num_expanded_macros_counter;
extern unsigned num_macro_tokens_counter;
static unsigned errors, diagnostics;

static bool
report (cpp_reader *, cpp_diagnostic_level level, cpp_warning_reason reason,
        rich_location *loc, const char *format, va_list *)
{
  ++diagnostics;
  fprintf (stderr, "%d %d %s", int (level), int (reason), format);
  for (unsigned i = 0; i < loc->get_num_locations (); ++i)
    fprintf (stderr, " %u", loc->get_loc (i));
  fputc ('\n', stderr);
  if (level == CPP_DL_FATAL || level == CPP_DL_ERROR)
    ++errors;
  if (level == CPP_DL_ICE)
    exit (4);
  return true;
}

void
fancy_abort (const char *file, int line, const char *fn)
{
  fprintf (stderr, "ABORT %s:%d %s\n", file, line, fn);
  exit (5);
}

expanded_location
linemap_client_expand_location_to_spelling_point (const line_maps *set,
                                                 location_t loc, location_aspect part)
{
  if (part == LOCATION_ASPECT_START)
    loc = set->get_start (loc);
  else if (part == LOCATION_ASPECT_FINISH)
    loc = set->get_finish (loc);
  const line_map_ordinary *map = nullptr;
  loc = linemap_resolve_location (set, loc, LRK_SPELLING_LOCATION, &map);
  return linemap_expand_location (set, map, loc);
}

static long long
cpu_ns ()
{
  timespec t;
  if (clock_gettime (CLOCK_PROCESS_CPUTIME_ID, &t))
    exit (6);
  return t.tv_sec * 1000000000LL + t.tv_nsec;
}

static void
emit (const cpp_token *t, location_t loc)
{
  printf ("%u %u %u %u ", unsigned (t->type), unsigned (t->flags), t->src_loc, loc);
  if (t->type == CPP_PADDING)
    {
      const cpp_token *source = t->val.source;
      if (source)
        printf ("src %u %u %u", unsigned (source->type), unsigned (source->flags), source->src_loc);
    }
  else if (t->type != CPP_EOF && t->type != CPP_PRAGMA && t->type != CPP_PRAGMA_EOL)
    cpp_output_token (t, stdout);
  putchar ('\n');
}

static void
maps (const line_maps *table)
{
  for (unsigned i = 0; i < LINEMAPS_MACRO_USED (table); ++i)
    {
      const auto *m = LINEMAPS_MACRO_MAP_AT (table, i);
      printf ("map %u %u %u %s\n", MAP_START_LOCATION (m), m->m_expansion,
              m->n_tokens, NODE_NAME (MACRO_MAP_MACRO (m)));
      if (m->n_tokens
          && fwrite (MACRO_MAP_LOCATIONS (m), sizeof (location_t), 2 * m->n_tokens, stdout)
             != 2 * m->n_tokens)
        exit (7);
    }
}

int
main (int argc, char **argv)
{
  if (argc != 6)
    return 2;
  const bool trace = !strcmp (argv[2], "trace");
  const bool replay = !strcmp (argv[3], "directives");
  const bool plain = !strcmp (argv[3], "plain");
  c_lang dialect = !strcmp (argv[4], "c17") ? CLK_STDC17
                   : !strcmp (argv[4], "cxx20") ? CLK_CXX20 : CLK_CXX17;
  line_maps table = {};
  linemap_init (&table, 1);
  table.m_round_alloc_size = [](size_t n) { return n; };
  table.default_range_bits = 5;
  cpp_reader *r = cpp_create_reader (dialect, nullptr, &table);
  cpp_get_callbacks (r)->diagnostic = report;
  auto *opts = cpp_get_options (r);
  opts->track_macro_expansion = atoi (argv[5]);
  opts->preprocessed = replay || plain;
  opts->directives_only = replay;
  cpp_post_options (r);
  cpp_init_iconv (r);
  if (!cpp_read_main_file (r, argv[1]))
    return 3;
  if (replay)
    cpp_init_special_builtins (r);
  else if (!plain)
    cpp_init_builtins (r, 1);
  unsigned long long count = 0, sum = 0;
  const long long start = cpu_ns ();
  for (;;)
    {
      location_t loc = 0;
      const cpp_token *t = cpp_get_token_with_location (r, &loc);
      if (trace)
        emit (t, loc);
      if (t->type == CPP_EOF)
        break;
      ++count;
      sum = sum * 33 + t->src_loc + (unsigned (t->type) << 8) + t->flags + loc;
    }
  long long elapsed = cpu_ns () - start;
  if (trace)
    maps (&table);
  cpp_finish (r, nullptr);
  printf ("tokens=%llu checksum=%llu maps=%u expansions=%u expanded_tokens=%u diagnostics=%u errors=%u\n",
          count, sum, LINEMAPS_MACRO_USED (&table), num_expanded_macros_counter,
          num_macro_tokens_counter, diagnostics, errors);
  if (!trace)
    printf ("cpu_ns=%lld\n", elapsed);
  cpp_destroy (r);
  return errors ? 1 : 0;
}
