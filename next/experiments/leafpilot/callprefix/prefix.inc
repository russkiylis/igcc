// SPDX-License-Identifier: GPL-3.0-or-later
// During a local rescan, the old definitions remain owned by the insn.
// Test the ABI clobbers against that prefix, without borrowing any element
// into a vector whose sort or destruction can free it.
static inline bool
igcc_match_call_defs (igcc_call_prefix *prefix, df_collection_rec *rec,
                      basic_block bb, df_insn_info *info, int flags,
                      const function_abi &callee, const HARD_REG_SET &defs)
{
  static const char none[FIRST_PSEUDO_REGISTER] = {};
  if (!prefix || flags || SIBLING_CALL_P (info->insn)
      || FAKE_CALL_P (info->insn) || !rec->def_vec.is_empty ()
      || memcmp (global_regs, none, sizeof (none)) != 0)
    return false;

  rtx sp = regno_reg_rtx[STACK_POINTER_REGNUM];
  if (!sp || !REG_P (sp) || REGNO (sp) != STACK_POINTER_REGNUM
      || REG_NREGS (sp) != 1)
    return false;

  HARD_REG_SET candidates = callee.full_reg_clobbers () & ~defs;
  CLEAR_HARD_REG_BIT (candidates, STACK_POINTER_REGNUM);
  df_ref old = info->defs;
  unsigned regno, before = 0, count = 0;
  hard_reg_set_iterator iter;
  EXECUTE_IF_SET_IN_HARD_REG_SET (candidates, 0, regno, iter)
    {
      if (!old || regno >= FIRST_PSEUDO_REGISTER)
        return false;
      rtx reg = regno_reg_rtx[regno];
      if (DF_REF_CLASS (old) != DF_REF_BASE
          || DF_REF_TYPE (old) != DF_REF_REG_DEF
          || DF_REF_FLAGS (old) != DF_REF_MAY_CLOBBER
          || DF_REF_REGNO (old) != regno
          || DF_REF_REG (old) != reg
          || DF_REF_INSN_INFO (old) != info
          || !reg || !REG_P (reg) || REGNO (reg) != regno
          || REG_NREGS (reg) != 1)
        return false;
      old = DF_REF_NEXT_LOC (old);
      before += regno < STACK_POINTER_REGNUM;
      ++count;
    }
  if (!count || (old && DF_REF_CLASS (old) != DF_REF_REGULAR))
    return false;

  // The normal loop interleaves one stack-pointer use with the clobbers.
  // Preserve its order and the order of all subsequent refs exactly.
  *prefix = {old, df->ref_order, count, false};
  df->ref_order += before;
  df_ref_record (DF_REF_BASE, rec, sp, nullptr, bb, info,
                 DF_REF_REG_USE, DF_REF_CALL_STACK_USAGE);
  df->ref_order += count - before;
  return true;
}

// Recreate independently owned records before sorting a nontrivial tail,
// or if a failed verification will install the candidate as a replacement.
static void
igcc_materialize_defs (df_collection_rec *rec, df_insn_info *info,
                       basic_block bb, const igcc_call_prefix &prefix)
{
  auto &defs = rec->def_vec;
  unsigned first = defs.length ();
  unsigned next = df->ref_order;
  unsigned order = prefix.order;
  for (df_ref old = info->defs; old != prefix.after; old = DF_REF_NEXT_LOC (old))
    {
      df_ref ref = df_ref_create_structure (DF_REF_BASE, rec, DF_REF_REG (old),
                                            nullptr, bb, info, DF_REF_REG_DEF,
                                            DF_REF_MAY_CLOBBER);
      DF_REF_ORDER (ref) = order++ + (DF_REF_REGNO (old) > STACK_POINTER_REGNUM);
    }
  df->ref_order = next;
  std::rotate (defs.begin (), defs.begin () + first, defs.end ());
}
