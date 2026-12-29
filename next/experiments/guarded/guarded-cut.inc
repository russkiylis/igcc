// SPDX-License-Identifier: GPL-3.0-or-later
// A snapshot may only serve a different private header if the old and
// new guard names were not consulted by the shared include. Research only.
extern void igcc_guard_observe (hashnode);
extern bool igcc_guard_unchanged (hashnode);
extern bool igcc_guard_frame (cpp_reader *, cpp_hashnode *, cpp_hashnode *);

static igcc_guard_layout igcc_layout;
static cpp_buffer *igcc_private;
static cpp_hashnode *igcc_guard_node;
static cpp_macro *igcc_original_macro;
static uchar igcc_guard_prefix[8192];

static cpp_hashnode *
igcc_existing_guard (cpp_reader *r, const uchar *p, const igcc_guard_layout &layout)
{
  return CPP_HASHNODE (ht_lookup (r->hash_table, p + layout.start,
                                  layout.length, HT_NO_INSERT));
}

static bool
igcc_inner (cpp_reader *r, cpp_buffer *b)
{
  if (!igcc_main || b->prev != igcc_main || !b->file || b->from_stage3
      || igcc_main->next_line != igcc_main->buf + igcc_cut
      || b->next_line < b->buf || b->next_line >= b->rlimit
      || b->sysp || b->return_at_eof)
    return false;
  const size_t n = b->next_line - b->buf;
  if (!n)
    {
      // The name must be entirely new, even as an undefined identifier.
      // In particular it cannot be waiting in an expansion from -D.
      if (igcc_private || !igcc_layout.parse (b->buf, b->rlimit - b->buf)
          || igcc_existing_guard (r, b->buf, igcc_layout))
        return false;
      igcc_private = b;
      memcpy (igcc_guard_prefix, b->buf, igcc_layout.end);
      return false;
    }
  if (b != igcc_private)
    return false;
  if (n == igcc_layout.after_define && !igcc_guard_node)
    {
      cpp_hashnode *node = igcc_existing_guard (r, igcc_guard_prefix, igcc_layout);
      if (!node || !igcc_guard_frame (r, node, nullptr))
        return false;
      igcc_guard_node = node;
      igcc_original_macro = node->value.macro;
      igcc_guard_observe (HT_NODE (node));
      return false;
    }
  if (n != igcc_layout.end || !igcc_guard_node || !b->if_stack
      || memcmp (b->buf, igcc_guard_prefix, n))
    return false;
  igcc_nested_cut = n;
  return true;
}

size_t
igcc_switch_guard (cpp_reader *r, const uchar *data, size_t len)
{
  igcc_guard_layout next;
  if (!igcc_guard_node || !igcc_guard_unchanged (HT_NODE (igcc_guard_node))
      || !igcc_guard_frame (r, igcc_guard_node, nullptr)
      || igcc_guard_node->value.macro != igcc_original_macro
      || !next.parse (data, len) || !igcc_layout.same (igcc_guard_prefix, next, data)
      || igcc_existing_guard (r, data, next))
    return 0;
  cpp_hashnode *replacement = cpp_lookup (r, data + next.start, next.length);
  if (!igcc_guard_frame (r, igcc_guard_node, replacement))
    return 0;
  igcc_guard_observe (nullptr);
  return next.end;
}
