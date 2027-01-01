// SPDX-License-Identifier: GPL-3.0-or-later
// Exact first-pass bookkeeping for recognized x86 moves. A description may
// combine alternatives whose classes, memory rules and costs agree.
enum igcc_move_kind : unsigned char
{
  IGCC_NONE, IGCC_R, IGCC_RM, IGCC_V, IGCC_MEM, IGCC_BK
};
struct igcc_move_entry
{
  unsigned alternatives;
  igcc_move_kind lhs, rhs;
  unsigned char penalty;
};
@TABLES
static inline void
igcc_apply_cost (rtx reg, unsigned side, reg_class_t cls, bool mem_p,
                 machine_mode mode, int alt_cost)
{
  struct costs *out = op_costs[side];
  cost_classes_t group = regno_cost_classes[REGNO (reg)];
  int memory = cls == NO_REGS ? frequency
               : (ira_memory_move_cost[mode][cls][side] - int (mem_p)) * frequency;
  int extra = alt_cost * frequency;
  out->mem_cost = MIN (out->mem_cost, memory + extra);
  for (int i = group->num - 1; i >= 0; --i)
    {
      reg_class_t dest = group->classes[i];
      int move = cls == NO_REGS ? ira_memory_move_cost[mode][dest][side]
                 : side == 0 ? ira_may_move_out_cost[mode][cls][dest]
                             : ira_may_move_in_cost[mode][dest][cls];
      int value = move * frequency + extra;
      out->cost[i] = MIN (out->cost[i], value);
    }
}

static inline int
igcc_move_costs (int n_alts, int n_ops, rtx *ops, machine_mode *modes,
                 const char **constraints, rtx_insn *insn, enum reg_class *pref,
                 alternative_mask preferred, int *allows_mem)
{
#if defined (TARGET_SSE) && defined (TARGET_AVX512F)
#ifdef ENABLE_PLUGIN
  if (flag_plugin_added)
    return 0;
#endif
  if (n_ops != 2 || (n_alts != 28 && n_alts != 18) || pref
      || INSN_CODE (insn) < 0 || GET_MODE (ops[0]) != modes[0]
      || GET_MODE (ops[1]) != modes[0] || modes[1] != modes[0]
      || recog_data.operand_type[0] != OP_OUT || recog_data.operand_type[1] != OP_IN
      || ira_dump_file || dump_file || flag_checking || CHECKING_P || GATHER_STATISTICS
      || GET_CODE (PATTERN (insn)) != SET || SET_DEST (PATTERN (insn)) != ops[0]
      || SET_SRC (PATTERN (insn)) != ops[1])
    return 0;
  const bool di = n_alts == 28;
  if (di)
    {
      if (modes[0] != DImode || strcmp (constraints[0], "@DI0")
          || strcmp (constraints[1], "@DI1"))
        return 0;
    }
  else if (modes[0] != SImode || strcmp (constraints[0], "@SI0")
           || strcmp (constraints[1], "@SI1"))
    return 0;
  rtx left = ops[0], right = ops[1];
  const bool lmem = MEM_P (left), rmem = MEM_P (right);
  const bool lreg = REG_P (left) && REGNO (left) >= FIRST_PSEUDO_REGISTER;
  const bool rreg = REG_P (right) && REGNO (right) >= FIRST_PSEUDO_REGISTER;
  machine_mode mode = modes[0];
  // Only pseudos have rows for the caller to consume.  Keep the ordinary
  // path if a hard-register copy could lazily initialize the move table.
  if (lmem && REG_P (right) && !rreg && ira_register_move_cost[mode])
    return 4;
  if (!((lreg && (rreg || rmem)) || (lmem && rreg)))
    return 0;
  // An ordinary integer alternative must reach the cost-table initializer.
  if (!(preferred & (di ? 9 : 1)))
    return 0;
  const reg_class_t r = ira_reg_class_subunion[NO_REGS][GENERAL_REGS];
  if (r == NO_REGS)
    return 0;
  reg_class_t v = reg_class_for_constraint (CONSTRAINT_v);
  if (v != NO_REGS)
    v = ira_reg_class_subunion[NO_REGS][v];
  const reg_class_t classes[] = {NO_REGS, r, r, v, NO_REGS, NO_REGS};
  const bool mem[] = {false, false, true, false, true, true};
  ira_init_register_move_cost_if_necessary (mode);
  unsigned n = di ? ARRAY_SIZE (igcc_di_entries) : ARRAY_SIZE (igcc_si_entries);
  const igcc_move_entry *entries = di ? igcc_di_entries : igcc_si_entries;
  for (unsigned i = 0; i < n; ++i)
    {
      igcc_move_entry e = entries[i];
      if (!(e.alternatives & preferred))
        continue;
      reg_class_t cl = classes[e.lhs], cr = classes[e.rhs];
      bool ml = mem[e.lhs], mr = mem[e.rhs];
      // A failed operand prevents GCC from visiting later operands.
      // A successful first operand can still affect its spill flag.
      allows_mem[0] |= ml;
      if (cl == NO_REGS && !ml)
        continue;
      allows_mem[1] |= mr;
      if (cr == NO_REGS && !mr)
        continue;
      if (rmem && e.rhs == IGCC_BK && !constraint_satisfied_p (right, CONSTRAINT_Bk))
        continue;
      int extra = e.penalty;
      if (lmem && !ml)
        extra += copy_cost (left, mode, cl, 0, NULL);
      if (rmem && !mr)
        extra += copy_cost (right, mode, cr, 1, NULL);
      if (lreg)
        igcc_apply_cost (left, 0, cl, ml, mode, extra);
      if (rreg)
        igcc_apply_cost (right, 1, cr, mr, mode, extra);
    }
  return lmem ? 2 : rmem ? 3 : 1;
#else
  return 0;
#endif
}
