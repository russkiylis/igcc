// Standalone libcpp client for check_patch.py. Never linked with a compiler.
#include <time.h>
#include "config.h"
#include "system.h"
#include "cpplib.h"
#include "internal.h"

unsigned long long calls, searches, slow_lines, max_notes, ranges, hits;

static bool bidi_mode;

static bool diagnostic (cpp_reader *r, cpp_diagnostic_level level,
                        cpp_warning_reason reason, rich_location *loc,
                        const char *format, va_list *)
{
  if (bidi_mode)
    {
      if (reason != CPP_W_BIDIRECTIONAL || level != CPP_DL_WARNING)
        exit (7);
      auto a = linemap_client_expand_location_to_spelling_point
        (r->line_table, loc->get_loc (), LOCATION_ASPECT_START);
      auto b = linemap_client_expand_location_to_spelling_point
        (r->line_table, loc->get_loc (), LOCATION_ASPECT_FINISH);
      if (a.line != b.line)
        exit (8);
      fprintf (stderr, "%u %d %d\n", unsigned (a.line), a.column, b.column);
      return true;
    }
  // Record the template and coordinates. GCC's diagnostic formatter is absent.
  fprintf (stderr, "%d:%d:%s", int (level), int (reason), format);
  for (unsigned i = 0; i < loc->get_num_locations (); ++i)
    fprintf (stderr, " %u", loc->get_loc (i));
  fputc ('\n', stderr);
  if (level == CPP_DL_ICE || level == CPP_DL_FATAL || level == CPP_DL_ERROR)
    exit (4);
  return true;
}

void fancy_abort (const char *file, int line, const char *fn)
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

static long long cpu_ns ()
{
  timespec t;
  if (clock_gettime (CLOCK_PROCESS_CPUTIME_ID, &t))
    exit (6);
  return t.tv_sec * 1000000000LL + t.tv_nsec;
}

int main (int argc, char **argv)
{
  if (argc != 6)
    return 2;
  const char *mode = argv[5];
  line_maps table = {};
  linemap_init (&table, 1);
  table.m_round_alloc_size = [](size_t n) { return n; };
  table.default_range_bits = atoi (argv[2]);
  const bool any = strcmp (mode, "any") == 0;
  bidi_mode = any || strcmp (mode, "unpaired") == 0;
  cpp_reader *r = cpp_create_reader (bidi_mode ? CLK_CXX23 : CLK_CXX17, nullptr, &table);
  if (bidi_mode)
    cpp_get_options (r)->cpp_warn_bidirectional
      = (any ? bidirectional_any : bidirectional_unpaired) | bidirectional_ucn;
  cpp_get_callbacks (r)->diagnostic = diagnostic;
  cpp_get_options (r)->trigraphs = (argv[3][0] == '1');
  cpp_get_options (r)->preprocessed = (argv[4][0] == '1');
  cpp_post_options (r);
  cpp_init_iconv (r);
  if (!cpp_read_main_file (r, argv[1]))
    return 3;

  // Isolated replay over the real bytes. This ratio is not a call-graph profile.
  if (strcmp (mode, "lines") == 0)
    {
      unsigned long long lines = 0;
      long long start = cpu_ns ();
      while (r->buffer->next_line < r->buffer->rlimit)
        {
          _cpp_clean_line (r);
          ++lines;
        }
      long long elapsed = cpu_ns () - start;
      printf ("lines=%llu cpu_ns=%lld\n", lines, elapsed);
      cpp_finish (r, nullptr);
      cpp_destroy (r);
      return 0;
    }

  bool trace = strcmp (mode, "trace") == 0;
  unsigned long long count = 0, checksum = 0;
  long long start = cpu_ns ();
  for (;;)
    {
      const cpp_token *t = cpp_get_token (r);
      if (t->type == CPP_EOF)
        break;
      ++count;
      checksum = checksum * 33 + t->src_loc + (unsigned (t->type) << 8) + t->flags;
      if (bidi_mode)
        {
          auto a = linemap_client_expand_location_to_spelling_point
            (&table, t->src_loc, LOCATION_ASPECT_START);
          auto b = linemap_client_expand_location_to_spelling_point
            (&table, t->src_loc, LOCATION_ASPECT_FINISH);
          printf ("%u %u %u %d %u %d ", unsigned (t->type), unsigned (t->flags),
                  unsigned (a.line), a.column, unsigned (b.line), b.column);
          cpp_output_token (t, stdout);
          putchar ('\n');
        }
      if (trace)
        {
          unsigned cached = table.info_ordinary.m_cache;
          source_range s = table.get_range_from_loc (t->src_loc);
          printf ("%u %u %u %u %u %u ", unsigned (t->type), unsigned (t->flags),
                  t->src_loc, s.m_start, s.m_finish, cached);
          cpp_output_token (t, stdout);
          putchar ('\n');
        }
    }
  long long elapsed = cpu_ns () - start;
  printf ("tokens=%llu checksum=%llu packed=%u unpacked=%u adhoc=%u last=%u high=%u\n",
          count, checksum, table.m_num_optimized_ranges, table.m_num_unoptimized_ranges,
          table.m_location_adhoc_data_map.curr_loc, table.highest_line, table.highest_location);
  if (strcmp (mode, "counts") == 0)
    printf ("lines=%llu searches=%llu slow=%llu max_notes=%llu ranges=%llu hits=%llu\n",
            calls, searches, slow_lines, max_notes, ranges, hits);
  if (strcmp (mode, "tokens") == 0)
    printf ("cpu_ns=%lld\n", elapsed);
  cpp_finish (r, nullptr);
  cpp_destroy (r);
}
