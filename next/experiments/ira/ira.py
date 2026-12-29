#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Four switches in GCC 16.2 ira-costs.cc. Never change the source or an installed tool."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

PIN="234e7f97ab15dbf8725e453a58880b7377ee5c518fe77f2dbab71af5aac17333"
HERE=Path(__file__).resolve().parent


def once(data, before, after):
    if data.count(before)!=1:
        raise ValueError("expected one source location "+repr(before))
    return data.replace(before,after)


def generate(data):
    if sha256(data).hexdigest()!=PIN:
        raise ValueError("unexpected ira-costs.cc")
    s=data.decode()
    a="static cost_classes all_cost_classes;"
    s=once(s,a,a+"\n\n"+(HERE/"policy.inc").read_text())
    a="initiate_regno_cost_classes (void)\n{"
    s=once(s,a,a+"""
  igcc_live = 0;
  if (igcc_ira.count)
    ++igcc_ira_stats.contexts;""")
    a="  delete cost_classes_htab;"
    s=once(s,a,"  igcc_live = 0;\n"+a)
    anchor="/* Setup cost classes for pseudo REGNO whose allocno class is ACLASS."
    before,tail=s.split(anchor)
    if tail.count("restrict_cost_classes (")!=3:
        raise ValueError("unexpected number of restrictions")
    s=before+(HERE/"memo.inc").read_text()+"\n"+anchor+tail.replace("restrict_cost_classes (","igcc_restrict (")
    a="  /* If we get here, we are set up to record the costs of all the"
    s=once(s,a,"  bool has_pseudo = false;\n"+a)
    a="      memcpy (op_costs[i], init_cost, struct_costs_size);"
    s=once(s,a,"")
    a="      if (MEM_P (op_mem))"
    s=once(s,a,"""      // All actual address uses are still processed below. A cost
      // accumulator is read only for a pseudo after SUBREG normalization.
      rtx value = recog_data.operand[i];
      bool consumes = (REG_P (value) && REGNO (value) >= FIRST_PSEUDO_REGISTER);
      if (consumes || GET_CODE (value) == SUBREG)
        has_pseudo = true;
      if (igcc_ira.count)
        igcc_ira_stats.pseudos += consumes;
      if (!(igcc_ira.mask & igcc_empty) || consumes || GET_CODE (value) == SUBREG)
        memcpy (op_costs[i], init_cost, struct_costs_size);

"""+a)
    a="  /* Check for commutative in a separate loop so everything will have"
    s=once(s,a,"""  if (igcc_ira.count)
    {
      ++igcc_ira_stats.scans;
      igcc_ira_stats.operands += recog_data.n_operands;
    }
  if ((igcc_ira.mask & igcc_empty) && !has_pseudo && INSN_CODE (insn) >= 0
      && !ira_dump_file)
    {
      // No direct pseudo can consume an alternative's final cost here.
      // Retain all address accounting and the special move path above.
      if (igcc_ira.count)
        {
          ++igcc_ira_stats.empty;
          igcc_ira_stats.alternatives += recog_data.n_alternatives;
        }
      return;
    }

"""+a)
    a="""\t  memcpy (total_allocno_costs, costs,
\t\t  max_struct_costs_size * ira_allocnos_num);"""
    s=once(s,a,"""\t  // COSTS uses this pass's stride. Retain the allocation
\t  // capacity but avoid copying the unused tail of the array.
\t  size_t capacity = size_t (max_struct_costs_size) * ira_allocnos_num;
\t  size_t active = struct_costs_size * ira_allocnos_num;
\t  if (igcc_ira.count)
\t    {
\t      if (active > capacity || ira_allocnos_num != cost_elements_num)
\t\tabort ();
\t      ++igcc_ira_stats.snapshots;
\t      igcc_ira_stats.copied += capacity;
\t      igcc_ira_stats.unused += capacity - active;
\t    }
\t  memcpy (total_allocno_costs, costs,
\t\t  (igcc_ira.mask & igcc_short) ? active : capacity);""")
    a="""  FOR_EACH_BB_FN (bb, cfun)
    {
      freq = REG_FREQ_FROM_BB (bb);
      ira_curr_regno_allocno_map
\t= ira_bb_nodes[bb->index].parent->regno_allocno_map;"""
    s=once(s,a,"""  // No test of a bit in an empty set can succeed. Keep the
  // loop over blocks so the final current-allocno map is unchanged.
  bool empty_equivs = ((igcc_ira.mask & igcc_nogain)
                       && bitmap_empty_p (&equiv_pseudos));
  if (igcc_ira.count)
    {
      ++igcc_ira_stats.lists;
      igcc_ira_stats.blank += empty_equivs;
    }
"""+a+"""
      if (empty_equivs)
        {
          if (igcc_ira.count)
            ++igcc_ira_stats.skipped_blocks;
          continue;
        }""")
    return s.encode()


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("input",type=Path)
    cli.add_argument("out",type=Path)
    o=cli.parse_args()
    data=generate(o.input.read_bytes())
    with o.out.open("xb") as f:
        f.write(data)
