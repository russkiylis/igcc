// SPDX-License-Identifier: GPL-3.0-or-later
// Only a live, top-level #ifndef with no #else and a matching empty
// #define is supported. Keep the source locations of the directive.
bool
igcc_guard_frame (cpp_reader *r, cpp_hashnode *before, cpp_hashnode *after)
{
  if_stack *f = r->buffer->if_stack;
  if (!f || f->next || f->was_skipping || !f->skip_elses || f->type != T_IFNDEF
      || !before || f->mi_cmacro != before || f->mi_def_cmacro || r->state.skipping
      || r->mi_cmacro == before || r->mi_ind_cmacro == before || r->mi_def_cmacro == before
      || before->type != NT_USER_MACRO || before->flags || before->deferred
      || !before->value.macro || before->value.macro->count
      || before->value.macro->fun_like || before->value.macro->syshdr)
    return false;
  if (after)
    {
      if (after->type != NT_VOID || after->flags || after->deferred
          || after->is_directive || after == before)
        return false;
      after->type = NT_USER_MACRO;
      after->value.macro = before->value.macro;
      f->mi_cmacro = after;
      _cpp_free_definition (before);
    }
  return true;
}
