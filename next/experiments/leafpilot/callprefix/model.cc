// SPDX-License-Identifier: GPL-3.0-or-later
// Compile the real prefix helper against a small model of its inputs.
// This exercises ownership and order arithmetic without a GCC build.
#include <algorithm>
#include <array>
#include <bitset>
#include <cassert>
#include <climits>
#include <cstdio>
#include <cstring>
#include <deque>
#include <vector>

constexpr unsigned FIRST_PSEUDO_REGISTER = 129;
constexpr unsigned STACK_POINTER_REGNUM = 7;
using HARD_REG_SET = std::bitset<FIRST_PSEUDO_REGISTER>;
using hard_reg_set_iterator = unsigned;
using basic_block = int;
#define CLEAR_HARD_REG_BIT(S, N) (S).reset (N)
#define EXECUTE_IF_SET_IN_HARD_REG_SET(S, L, N, IT) \
  for ((IT) = (L); (IT) < FIRST_PSEUDO_REGISTER; ++(IT)) \
    if (((N) = (IT), (S).test (N)))
struct function_abi {
  HARD_REG_SET full;
  HARD_REG_SET full_reg_clobbers () const { return full; }
};

struct reg { unsigned number, width; };
using rtx = reg *;
rtx regno_reg_rtx[FIRST_PSEUDO_REGISTER];
char global_regs[FIRST_PSEUDO_REGISTER];
#define REG_P(R) ((R) != nullptr)
#define REGNO(R) ((R)->number)
#define REG_NREGS(R) ((R)->width)
struct insn_state { bool sibling, fake; };
#define SIBLING_CALL_P(I) ((I)->sibling)
#define FAKE_CALL_P(I) ((I)->fake)

enum { DF_REF_BASE, DF_REF_REGULAR, DF_REF_REG_DEF, DF_REF_REG_USE,
       DF_REF_MAY_CLOBBER, DF_REF_CALL_STACK_USAGE };
struct df_insn_info;
struct ref;
using df_ref = ref *;
struct ref {
  unsigned cl, type, flags, regno;
  rtx reg;
  df_insn_info *info;
  df_ref next;
  unsigned order;
};
struct df_insn_info { insn_state *insn; df_ref defs; };
#define DF_REF_CLASS(R) ((R)->cl)
#define DF_REF_TYPE(R) ((R)->type)
#define DF_REF_FLAGS(R) ((R)->flags)
#define DF_REF_REGNO(R) ((R)->regno)
#define DF_REF_REG(R) ((R)->reg)
#define DF_REF_INSN_INFO(R) ((R)->info)
#define DF_REF_NEXT_LOC(R) ((R)->next)
#define DF_REF_ORDER(R) ((R)->order)

struct refs : std::vector<df_ref> {
  unsigned length () const { return static_cast<unsigned> (size ()); }
  bool is_empty () const { return empty (); }
};
struct df_collection_rec {
  refs def_vec, use_vec;
  std::deque<ref> pool;
};
struct df_state { unsigned ref_order; } state;
df_state *df = &state;
struct igcc_call_prefix {
  df_ref after;
  unsigned order;
  unsigned count;
  bool materialized;
};

static df_ref
df_ref_create_structure (unsigned cl, df_collection_rec *rec, rtx r, void *,
                         basic_block, df_insn_info *info, unsigned type,
                         unsigned flags)
{
  rec->pool.push_back ({cl, type, flags, r->number, r, info, nullptr, df->ref_order++});
  auto p = &rec->pool.back ();
  (type == DF_REF_REG_DEF ? rec->def_vec : rec->use_vec).push_back (p);
  return p;
}

#define df_ref_record df_ref_create_structure
#include "prefix.inc"

static unsigned seed = 692849;
static unsigned draw () { return seed = seed * 1103515245U + 12345U; }

int main ()
{
  reg regs[FIRST_PSEUDO_REGISTER] {};
  for (unsigned i = 0; i < FIRST_PSEUDO_REGISTER; i++)
    {
      regs[i] = {i, 1};
      regno_reg_rtx[i] = &regs[i];
    }
  constexpr unsigned runs = 20000;
  for (unsigned round = 0; round < runs; ++round)
    {
      insn_state insn {};
      df_insn_info info {&insn, nullptr};
      function_abi abi {};
      HARD_REG_SET explicit_defs {};
      std::deque<ref> chain;
      std::vector<unsigned> expected;
      unsigned start = (round % 3 ? draw () : UINT_MAX - 4);
      unsigned next = start, sp_order = 0;
      unsigned regular = round % 5;
      for (unsigned i = 0; i < FIRST_PSEUDO_REGISTER; ++i)
        {
          abi.full[i] = round % 17 && (draw () & 0x8000U);
          explicit_defs[i] = (draw () % 5 == 1);
          if (i == STACK_POINTER_REGNUM)
            sp_order = next++;
          else if (abi.full[i] && !explicit_defs[i])
            {
              chain.push_back ({DF_REF_BASE, DF_REF_REG_DEF, DF_REF_MAY_CLOBBER,
                                i, &regs[i], &info, nullptr, draw ()});
              expected.push_back (next++);
            }
        }
      ref tail {DF_REF_REGULAR, DF_REF_REG_DEF, 0, 0, &regs[0], &info, nullptr, 0};
      df_ref after = (round & 1) ? &tail : nullptr;
      info.defs = after;
      for (auto it = chain.rbegin (); it != chain.rend (); ++it)
        {
          it->next = info.defs;
          info.defs = &*it;
        }
      df->ref_order = start;
      df_collection_rec rec;
      igcc_call_prefix prefix {};
      auto matches = [&] (int flags = 0) {
        return igcc_match_call_defs (&prefix, &rec, 0, &info, flags, abi, explicit_defs);
      };
      if (chain.empty ())
        {
          assert (!matches () && df->ref_order == start);
          continue;
        }
      insn.fake = true;
      assert (!matches ());
      insn.fake = false;
      insn.sibling = true;
      assert (!matches ());
      insn.sibling = false;
      global_regs[2] = 1;
      assert (!matches ());
      global_regs[2] = 0;
      assert (!matches (1));
      auto &bad = chain[draw () % chain.size ()];
      auto saved = bad;
      bad.flags ^= 64;
      assert (!matches ());
      bad = saved;
      bad.info = nullptr;
      assert (!matches ());
      bad = saved;
      bad.reg->width = 2;
      assert (!matches ());
      bad.reg->width = 1;
      bad.regno += 1;
      assert (!matches ());
      bad = saved;
      assert (!prefix.count && !rec.pool.size () && df->ref_order == start);
      assert (matches ());
      assert (prefix.after == after && !prefix.materialized);
      assert (prefix.count == chain.size () && prefix.order == start);
      assert (rec.def_vec.empty () && rec.use_vec.size () == 1);
      assert (rec.use_vec[0]->order == sp_order && df->ref_order == next);
      std::vector<df_ref> extra;
      for (unsigned i = 0; i < regular; i++)
        extra.push_back (df_ref_create_structure (DF_REF_REGULAR, &rec, &regs[i],
                                                  nullptr, 0, &info, DF_REF_REG_DEF, 0));
      igcc_materialize_defs (&rec, &info, 0, prefix);
      assert (df->ref_order == next + regular);
      assert (rec.def_vec.size () == chain.size () + regular);
      for (unsigned i = 0; i < chain.size (); i++)
        {
          auto ref = rec.def_vec[i];
          assert (ref != &chain[i] && ref->reg == chain[i].reg);
          assert (ref->order == expected[i] && ref->flags == DF_REF_MAY_CLOBBER);
        }
      for (unsigned i = 0; i < regular; ++i)
        assert (rec.def_vec[chain.size () + i] == extra[i] && extra[i]->order == next + i);
    }
  std::printf ("checked %u register masks\n", runs);
}
