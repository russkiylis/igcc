// SPDX-License-Identifier: GPL-3.0-or-later
// Run the complete stock collector a second time with the original
// next-order value. Check all retained or materialized refs, including
// ordinals that the standard equality predicates deliberately ignore.
static struct igcc_call_counts
{
  unsigned long long calls, enabled, matched, unchanged, changed, skipped, restored;
  ~igcc_call_counts ()
  {
    fprintf (stderr, "igcc-callprefix-audit %llu %llu %llu %llu %llu %llu %llu\n",
             calls, enabled, matched, unchanged, changed, skipped, restored);
  }
} igcc_calls;

static void
igcc_check_ref (df_ref actual, df_ref control)
{
  if (!df_ref_equal_p (actual, control)
      || DF_REF_ORDER (actual) != DF_REF_ORDER (control)
      || DF_REF_FLAGS (actual) != DF_REF_FLAGS (control))
    abort ();
}

static void
igcc_check_candidate (df_collection_rec *rec, basic_block bb,
                      df_insn_info *info, unsigned start_order,
                      const igcc_call_prefix &prefix, bool same)
{
  unsigned end_order = df->ref_order;
  df_collection_rec full;
  df->ref_order = start_order;
  df_insn_refs_collect (&full, bb, info);
  if (df->ref_order != end_order)
    abort ();
  bool expected = (df_refs_verify (&full.def_vec, info->defs, false)
                   && df_refs_verify (&full.use_vec, info->uses, false)
                   && df_refs_verify (&full.eq_use_vec, info->eq_uses, false)
                   && df_mws_verify (&full.mw_vec, info->mw_hardregs, false));
  unsigned drop = same && !prefix.materialized ? prefix.count : 0;
  if (same != expected || rec->def_vec.length () + drop != full.def_vec.length ()
      || rec->use_vec.length () != full.use_vec.length ()
      || rec->eq_use_vec.length () != full.eq_use_vec.length ()
      || rec->mw_vec.length () != full.mw_vec.length ())
    abort ();
  if (drop)
    {
      auto old = info->defs;
      for (unsigned i = 0; i < drop; ++i)
        {
          df_ref ref = full.def_vec[i];
          if (!old || !df_ref_equal_p (old, ref)
              || DF_REF_FLAGS (old) != DF_REF_FLAGS (ref)
              || DF_REF_ORDER (ref) != (prefix.order + i
                                        + (DF_REF_REGNO (ref) > STACK_POINTER_REGNUM)))
            abort ();
          old = DF_REF_NEXT_LOC (old);
        }
      if (old != prefix.after)
        abort ();
    }
  for (unsigned i = 0; i < rec->def_vec.length (); ++i)
    igcc_check_ref (rec->def_vec[i], full.def_vec[i + drop]);
  for (unsigned i = 0; i < rec->use_vec.length (); ++i)
    igcc_check_ref (rec->use_vec[i], full.use_vec[i]);
  for (unsigned i = 0; i < rec->eq_use_vec.length (); ++i)
    igcc_check_ref (rec->eq_use_vec[i], full.eq_use_vec[i]);
  for (unsigned i = 0; i < rec->mw_vec.length (); ++i)
    if (!df_mw_equal_p (rec->mw_vec[i], full.mw_vec[i])
        || rec->mw_vec[i]->mw_order != full.mw_vec[i]->mw_order)
      abort ();
  df_free_collection_rec (&full);
  ++igcc_calls.matched;
  igcc_calls.unchanged += same;
  igcc_calls.changed += !same;
  igcc_calls.skipped += drop;
  igcc_calls.restored += prefix.count - drop;
}
