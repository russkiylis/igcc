// SPDX-License-Identifier: GPL-3.0-or-later
// Isolate a plain type parameter. No partial reduction, typedef rewriting,
// pack expansion, qualifier merging or diagnostic can take this path.
namespace {
enum igcc_subst_mode { SUBST_NORMAL, SUBST_QUALS, SUBST_FLAT, SUBST_LEVELS, SUBST_COUNT };
struct igcc_subst_stats
{
  unsigned long long calls, parameters, flat, nested, matched;
  unsigned long long substituted, plain, qualified, unchanged;
};
static igcc_subst_stats igcc_subst_totals;

static void
igcc_subst_show ()
{
  const auto &v = igcc_subst_totals;
  fprintf (stderr, "igcc-subst %llu %llu %llu %llu %llu %llu %llu %llu %llu\n",
           v.calls, v.parameters, v.flat, v.nested, v.matched,
           v.substituted, v.plain, v.qualified, v.unchanged);
}

static igcc_subst_mode
igcc_subst_select ()
{
  const char *s = getenv ("IGCC_EXPERIMENT_SUBST");
  if (!s || !*s || !strcmp (s, "normal"))
    return SUBST_NORMAL;
  if (!strcmp (s, "quals"))
    return SUBST_QUALS;
  if (!strcmp (s, "flat"))
    return SUBST_FLAT;
  if (!strcmp (s, "levels"))
    return SUBST_LEVELS;
  if (!strcmp (s, "count") && !atexit (igcc_subst_show))
    return SUBST_COUNT;
  abort ();
}

static const igcc_subst_mode igcc_subst = igcc_subst_select ();

static inline tree
igcc_plain_argument (tree t, tree args, tsubst_flags_t complain)
{
  if (!args || TREE_CODE (args) != TREE_VEC || TREE_VEC_LENGTH (args) <= 0
      || (complain & tf_dguide) || modules_p ()
      || TREE_TYPE (t) == error_mark_node || TREE_TYPE (t) == unknown_type_node
      || TYPE_QUALS (t) != TYPE_UNQUALIFIED || typedef_variant_p (t))
    return NULL_TREE;

  // t is a TEMPLATE_TYPE_PARM. Its level and index come from the same
  // TEMPLATE_PARM_INDEX as template_parm_level_and_index. Level zero is
  // reserved for placeholders. Short or absent levels must be reduced by GCC.
  int level = TEMPLATE_TYPE_LEVEL (t);
  int index = TEMPLATE_TYPE_IDX (t);
  bool multi = TMPL_ARGS_HAVE_MULTIPLE_LEVELS (args);
  if (level <= 0 || index < 0)
    return NULL_TREE;
  if (multi)
    {
      if (igcc_subst == SUBST_FLAT || level > TREE_VEC_LENGTH (args))
        return NULL_TREE;
      args = TREE_VEC_ELT (args, level - 1);
      if (!args || TREE_CODE (args) != TREE_VEC)
        return NULL_TREE;
    }
  else if (level != 1)
    return NULL_TREE;
  if (index >= TREE_VEC_LENGTH (args))
    return NULL_TREE;

  tree arg = TREE_VEC_ELT (args, index);
  if (!arg || arg == error_mark_node || !TYPE_P (arg) || ARGUMENT_PACK_P (arg))
    return NULL_TREE;

  if (igcc_subst == SUBST_COUNT)
    ++(multi ? igcc_subst_totals.nested : igcc_subst_totals.flat);
  return arg;
}
} // namespace
