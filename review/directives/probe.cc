// A standalone client of GCC's libcpp for observing CPP_DO_print, including CR.
#include "config.h"
#include "system.h"
#include "cpplib.h"
#include "internal.h"

static bool failed;

static bool diagnostic (cpp_reader *, cpp_diagnostic_level level, cpp_warning_reason,
                        rich_location *, const char *format, va_list *)
{
  if (level == CPP_DL_ICE || level == CPP_DL_FATAL)
    exit (3);
  fprintf (stderr, "%d %s\n", int (level), format);
  if (level == CPP_DL_ERROR)
    failed = true;
  return true;
}

static void output (cpp_reader *, CPP_DO_task task, void *state, ...)
{
  if (task == CPP_DO_location)
    return;
  if (task != CPP_DO_print)
    exit (4); // These inputs do not contain module declarations.
  va_list args;
  va_start (args, state);
  *static_cast<unsigned *> (state) += va_arg (args, unsigned);
  const unsigned char *text = va_arg (args, const unsigned char *);
  ptrdiff_t size = va_arg (args, ptrdiff_t);
  va_end (args);
  if (size < 0 || fwrite (text, 1, size, stdout) != size_t (size))
    exit (5);
}

int main (int argc, char **argv)
{
  if (argc != 2 && argc != 3)
    return 2;
  line_maps table = {};
  linemap_init (&table, 1);
  table.m_round_alloc_size = [](size_t n) { return n; };
  table.default_range_bits = 5;
  cpp_reader *r = cpp_create_reader (CLK_CXX20, nullptr, &table);
  cpp_get_callbacks (r)->diagnostic = diagnostic;
  cpp_get_options (r)->directives_only = 1;
  if (argc == 3 && !strcmp (argv[2], "-trigraphs"))
    cpp_get_options (r)->trigraphs = 1;
  cpp_post_options (r);
  cpp_init_iconv (r);
  if (!cpp_read_main_file (r, argv[1]))
    return 6;
  unsigned lines = 0;
  cpp_directive_only_process (r, &lines, output);
  cpp_finish (r, nullptr);
  cpp_destroy (r);
  fprintf (stderr, "lines=%u\n", lines);
  return failed ? 1 : 0;
}

void fancy_abort (const char *file, int line, const char *fn)
{
  fprintf (stderr, "ABORT %s:%d %s\n", file, line, fn);
  exit (7);
}

expanded_location
linemap_client_expand_location_to_spelling_point (const line_maps *set,
                                                  location_t loc, location_aspect aspect)
{
  if (aspect == LOCATION_ASPECT_START)
    loc = set->get_start (loc);
  else if (aspect == LOCATION_ASPECT_FINISH)
    loc = set->get_finish (loc);
  const line_map_ordinary *map = nullptr;
  loc = linemap_resolve_location (set, loc, LRK_SPELLING_LOCATION, &map);
  return linemap_expand_location (set, map, loc);
}
