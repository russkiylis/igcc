// SPDX-License-Identifier: GPL-3.0-or-later
// After selecting a sibling, continue through its private header and any
// later includes. Arm the next break in the main file only in this child.
// The original parser waits for that child and is reusable after it exits.
bool
igcc_arm_deeper (cpp_reader *r, size_t bytes)
{
  cpp_buffer *b = r->buffer;
  if (!igcc_inside_header || !b || !b->prev || igcc_pending || igcc_main)
    return false;
  b = b->prev;
  if (!b->file || b->file != r->main_file || b->from_stage3
      || bytes >= size_t (b->rlimit - b->buf)
      || bytes <= size_t (b->next_line - b->buf)
      || b->buf[bytes - 1] != '\n')
    return false;
  // Keep the previous converted input alive. Some source pointers still
  // refer to it. The first reload has already installed our exit hook.
  igcc_first_source = igcc_replacement;
  igcc_replacement = nullptr;
  igcc_prefix = XNEWVEC (uchar, bytes);
  memcpy (igcc_prefix, b->buf, bytes);
  igcc_inside_header = false;
  igcc_main = b;
  igcc_cut = bytes;
  return true;
}
