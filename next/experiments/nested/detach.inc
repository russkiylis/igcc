// SPDX-License-Identifier: GPL-3.0-or-later
// cpp_included[_before] tests the recorded lookup, not stack_count. Leaving
// the previous input in the table would give the new TU a false history.
// We only support an unaliased, one-entry lookup. Keep the strings alive
// until the worker finishes since diagnostics can still hold references.
static _cpp_file *igcc_retired_files;
static void
igcc_release_retired ()
{
  while (igcc_retired_files)
    {
      _cpp_file *next = igcc_retired_files->next_file;
      destroy_cpp_file (igcc_retired_files);
      igcc_retired_files = next;
    }
}

static bool
igcc_detach (cpp_reader *r, _cpp_file *old, location_t &where)
{
  if (!old || !old->name || old->fd != -1 || old->err_no || old->stack_count != 1)
    return false;
  void **slot = htab_find_slot_with_hash (r->file_hash, old->name,
                                          htab_hash_string (old->name), NO_INSERT);
  auto *item = slot ? static_cast<cpp_file_hash_entry *> (*slot) : nullptr;
  if (!item || !item->start_dir || item->u.file != old || item->next)
    return false;
  _cpp_file **owner = &r->all_files;
  while (*owner && *owner != old)
    owner = &(*owner)->next_file;
  if (!*owner || (!igcc_retired_files && atexit (igcc_release_retired)))
    return false;
  where = item->location;
  htab_clear_slot (r->file_hash, slot);
  *owner = old->next_file;
  old->next_file = igcc_retired_files;
  igcc_retired_files = old;
  return true;
}
