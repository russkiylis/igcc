// SPDX-License-Identifier: GPL-3.0-or-later
static inline cost_classes_t
igcc_restrict (cost_classes_t full, machine_mode mode, const_hard_reg_set regs)
{
  if (!(igcc_ira.mask & igcc_sets))
    return restrict_cost_classes (full, mode, regs);

  unsigned i = ((reinterpret_cast<uintptr_t> (full) >> 4)
                ^ static_cast<unsigned> (mode)) & 31;
  unsigned bit = 1u << i;
  igcc_restriction &entry = igcc_last[i];
  if (igcc_ira.count)
    ++igcc_ira_stats.restricted;
  if ((igcc_live & bit) && entry.full == full && entry.mode == mode
      && entry.allowed == regs && entry.reserved == ira_no_alloc_regs)
    {
      if (igcc_ira.count)
        {
          ++igcc_ira_stats.saved;
          if (entry.result != restrict_cost_classes (full, mode, regs))
            abort ();
        }
      return entry.result;
    }
  cost_classes_t answer = restrict_cost_classes (full, mode, regs);
  entry.full = full;
  entry.mode = mode;
  entry.allowed = regs;
  entry.reserved = ira_no_alloc_regs;
  entry.result = answer;
  igcc_live |= bit;
  return answer;
}
