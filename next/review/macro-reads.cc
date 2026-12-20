// SPDX-License-Identifier: GPL-3.0-or-later
// Lab-only GCC 16 C++ plugin. The private binary stream contains sources.
// The paired driver removes it after checking the unchanged objects.
#include <cstdio>
#include <cstring>
#include "gcc-plugin.h"
#include "plugin-version.h"
#include "c-family/c-pragma.h"

int plugin_is_GPL_compatible;
namespace {
FILE *events;
unsigned depth;
unsigned long long written;
void (*prior_file) (cpp_reader *, const line_map_ordinary *);
void (*prior_used) (cpp_reader *, location_t, cpp_hashnode *);

void record (int tag, const char *text = "")
{
  size_t n = strlen (text);
  written += 5 + n;
  if (written > 128ULL * 1024 * 1024)
    abort ();
  unsigned char hdr[5];
  hdr[0] = tag;
  for (int i = 0; i < 4; ++i)
    hdr[i+1] = (n >> (8*i)) & 255;
  if (fwrite (hdr, 1, sizeof hdr, events) != sizeof hdr
      || (n && fwrite (text, 1, n, events) != n))
    abort ();
}

void change (cpp_reader *reader, const line_map_ordinary *map)
{
  if (map && map->reason == LC_ENTER && !MAIN_FILE_P (map))
    {
      record ('E', LINEMAP_FILE (map));
      ++depth;
    }
  else if (map && map->reason == LC_LEAVE && depth)
    {
      record ('L');
      --depth;
    }
  if (prior_file)
    prior_file (reader, map);
}

void used (cpp_reader *reader, location_t loc, cpp_hashnode *node)
{
  if (depth)
    {
      if (cpp_user_macro_p (node) && node->value.macro)
        record ('D', (const char *) cpp_macro_definition (reader, node));
      else
        record (cpp_macro_p (node) ? 'B' : 'U', (const char *) NODE_NAME (node));
    }
  if (prior_used)
    prior_used (reader, loc, node);
}

void begin (void *, void *)
{
  cpp_callbacks *cb = cpp_get_callbacks (parse_in);
  prior_file = cb->file_change;
  prior_used = cb->used;
  cb->file_change = change;
  cb->used = used;
  record ('S');
}

void finish (void *, void *)
{
  if (depth)
    abort ();
  record ('F');
  if (fclose (events))
    abort ();
}
}

int plugin_init (plugin_name_args *info, plugin_gcc_version *version)
{
  if (!plugin_default_version_check (version, &gcc_version) || info->argc != 1
      || strcmp (info->argv[0].key, "out") || !info->argv[0].value)
    return 1;
  events = fopen (info->argv[0].value, "wbx");
  if (!events)
    return 1;
  register_callback (info->base_name, PLUGIN_START_UNIT, begin, nullptr);
  register_callback (info->base_name, PLUGIN_FINISH, finish, nullptr);
  return 0;
}
