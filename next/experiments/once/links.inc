// SPDX-License-Identifier: GPL-3.0-or-later
// Inside libcpp/files.cc, not a public API. The head and each marked file
// point to the first older marked file, including files marked by #import.
// For unmarked non-head entries the shortcut is deliberately unspecified.
static void
igcc_link (cpp_reader *r, _cpp_file *entry)
{
  _cpp_file *head = r->all_files;
  entry->next_file = head;
  entry->earlier_once = head && !head->once_only ? head->earlier_once : head;
  r->all_files = entry;
}

// A header can be marked after other files have been inserted, for
// instance in an #import following an earlier #include. Preserve list
// order even then, since a candidate read can report an error.
static void
igcc_mark (cpp_reader *r, _cpp_file *entry)
{
  _cpp_file *previous = r->all_files;
  if (!previous || entry == previous || entry->once_only)
    return;
  for (_cpp_file *it = previous->next_file; it; it = it->next_file)
    {
      if (it == entry)
        {
          entry->earlier_once = previous->earlier_once;
          previous->earlier_once = entry;
          return;
        }
      if (it->once_only)
        previous = it;
    }
}
