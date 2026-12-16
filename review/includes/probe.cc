// A one-shot libcpp client for the deferred diagnostics and guard cases.
// Compile with the Debian GCC 14 libcpp object set, replacing files.o only.
#include "config.h"
#include "system.h"
#include "cpplib.h"
#include "internal.h"

static bool failed;

static bool
report (cpp_reader *, cpp_diagnostic_level level, cpp_warning_reason,
        rich_location *, const char *format, va_list *)
{
  fprintf (stderr, "%d %s\n", int (level), format);
  if (level == CPP_DL_FATAL || level == CPP_DL_ERROR)
    failed = true;
  if (level == CPP_DL_ICE)
    exit (3);
  return true;
}

int
main (int argc, char **argv)
{
  if (argc != 2 || (strcmp (argv[1], "test.c") && strcmp (argv[1], "test.cc")))
    return 2;
  line_maps table = {};
  linemap_init (&table, 1);
  table.m_round_alloc_size = [](size_t n) { return n; };
  table.default_range_bits = 5;
  cpp_reader *r = cpp_create_reader (!strcmp (argv[1], "test.c") ? CLK_STDC17 : CLK_CXX17,
                                     nullptr, &table);
  cpp_get_callbacks (r)->diagnostic = report;
  cpp_dir dirs[3] = {};
  char quotes[] = "quotes", inc[] = "inc", inc2[] = "inc2";
  dirs[0].name = quotes;
  dirs[1].name = inc;
  dirs[2].name = inc2;
  dirs[0].next = dirs + 1;
  dirs[1].next = dirs + 2;
  cpp_set_include_chains (r, dirs, dirs + 1, 0);
  cpp_post_options (r);
  cpp_init_iconv (r);
  if (!cpp_read_main_file (r, argv[1]))
    return 4;
  cpp_init_builtins (r, 1);
  if (getenv ("IGCC_TEST_HEADER_API"))
    {
      _cpp_fake_include (r, "fake.h");
      if (!cpp_included (r, "fake.h")
          || !cpp_probe_header_unit (r, "target.h", true, 0))
        return 6;
      _cpp_fake_include (r, "padding.h");
      for (unsigned i = 0; i < 2; ++i)
        if (!_cpp_find_header_unit (r, "target.h", true, 0))
          return 7;
      cpp_get_callbacks (r)->missing_header
        = [](cpp_reader *p, const char *name, cpp_dir **dir) -> const char *
          {
            if (strcmp (name, "virtual.h"))
              return nullptr;
            *dir = p->bracket_include;
            return xstrdup ("inc/provider.h");
          };
    }
  while (cpp_get_token (r)->type != CPP_EOF)
    ;
  cpp_finish (r, nullptr);
  // Exit immediately. This is not a test of cpp_destroy or reader reuse.
  return failed ? 1 : 0;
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
