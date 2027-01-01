// SPDX-License-Identifier: GPL-3.0-or-later
// Exercise the generated helper on small, variable cost matrices. This is an
// independent model of the covered data, separate from the GCC audit build.
#include <algorithm>
#include <cassert>
#include <cstring>
#include <random>

#define ARRAY_SIZE(x) (sizeof(x) / sizeof(*(x)))
#define MIN(x, y) std::min ((x), (y))
#define TARGET_SSE 1
#define TARGET_AVX512F 1
#define ENABLE_PLUGIN 1
#define GET_MODE(x) ((x)->mode)
#define MEM_P(x) ((x)->reg == -1)
#define REG_P(x) ((x)->reg >= 0)
#define REGNO(x) ((x)->reg)
#define INSN_CODE(x) ((x)->code)
#define PATTERN(x) (x)
#define GET_CODE(x) ((x)->kind)
#define SET_DEST(x) ((x)->to)
#define SET_SRC(x) ((x)->from)
constexpr int FIRST_PSEUDO_REGISTER = 2;
enum machine_mode { SImode, DImode };
enum reg_class { NO_REGS, GENERAL_REGS, VECTOR_REGS, OTHER_REGS, N_REG_CLASSES };
enum { SET, OP_OUT, OP_IN, CONSTRAINT_Bk, CONSTRAINT_v };
using reg_class_t = reg_class;
using alternative_mask = unsigned long long;
struct node { machine_mode mode; int reg; };
using rtx = node *;
struct rtx_insn { int code, kind; rtx to, from; };
struct { int operand_type[2]; } recog_data = {{OP_OUT, OP_IN}};
static bool flag_plugin_added, ira_dump_file, dump_file, flag_checking;
static bool CHECKING_P, GATHER_STATISTICS, vector_ok, address_ok;
struct costs { int mem_cost, cost[N_REG_CLASSES]; };
struct cost_classes { int num; reg_class classes[N_REG_CLASSES]; };
using cost_classes_t = cost_classes *;
static cost_classes_t regno_cost_classes[4];
static costs *op_costs[2];
static int frequency;
static bool ira_register_move_cost[2];
static reg_class ira_reg_class_subunion[N_REG_CLASSES][N_REG_CLASSES];
static int ira_memory_move_cost[2][N_REG_CLASSES][2];
static int ira_may_move_in_cost[2][N_REG_CLASSES][N_REG_CLASSES];
static int ira_may_move_out_cost[2][N_REG_CLASSES][N_REG_CLASSES];
static int copy_values[2][N_REG_CLASSES];

static void ira_init_register_move_cost_if_necessary (machine_mode mode)
{
  ira_register_move_cost[mode] = true;
}
static reg_class reg_class_for_constraint (int code)
{
  assert (code == CONSTRAINT_v);
  return vector_ok ? VECTOR_REGS : NO_REGS;
}
static bool constraint_satisfied_p (rtx x, int code)
{
  assert (MEM_P (x) && code == CONSTRAINT_Bk);
  return address_ok;
}
static int copy_cost (rtx x, machine_mode m, reg_class c, int side, void *)
{
  assert (MEM_P (x) && GET_MODE (x) == m && c != NO_REGS);
  return copy_values[side][c];
}

#include "generated.inc"

// Unmerged alternatives, independently enumerated from i386.md. The symbols
// describe a scalar register, register or memory, memory, vector, special
// memory, and an unavailable operand respectively.
struct entry { int bit; char dst, src; int penalty; };
static const entry di[] = {
  {0,'r','g',0}, {1,'m','r',0}, {3,'r','g',0}, {5,'m','r',0},
  {9,'m','-',2}, {13,'v','v',4}, {14,'v','b',2}, {15,'m','v',2},
  {16,'m','v',0}, {19,'r','v',4}, {20,'v','r',2}
};
static const entry si[] = {
  {0,'r','g',0}, {1,'m','r',0}, {5,'m','-',2}, {9,'v','v',4},
  {10,'v','b',2}, {11,'m','v',2}, {12,'r','v',4}, {13,'v','r',2},
  {16,'m','-',0}
};

static void expected (machine_mode m, unsigned mask, rtx *operands,
                      costs values[2], int *spill)
{
  const entry *rows = m == DImode ? di : si;
  size_t size = m == DImode ? ARRAY_SIZE (di) : ARRAY_SIZE (si);
  for (size_t j = 0; j < size; ++j)
    {
      const entry &item = rows[j];
      if (!(mask & (1u << item.bit)))
        continue;
      int cost = item.penalty;
      reg_class classes[2];
      bool allowed[2], fail = false;
      for (int side = 0; side != 2; ++side)
        {
          char kind = side ? item.src : item.dst;
          allowed[side] = kind == 'g' || kind == 'm' || kind == 'b';
          spill[side] |= allowed[side];
          reg_class c = NO_REGS;
          if (kind == 'r' || kind == 'g')
            c = GENERAL_REGS;
          else if (kind == 'v' && vector_ok)
            c = VECTOR_REGS;
          classes[side] = ira_reg_class_subunion[NO_REGS][c];
          if (MEM_P (operands[side]))
            {
              if (allowed[side] && (kind != 'b' || address_ok))
                continue;
              if (classes[side] != NO_REGS)
                {
                  cost += copy_values[side][classes[side]];
                  continue;
                }
              fail = true;
              break;
            }
          if (!allowed[side] && classes[side] == NO_REGS)
            {
              fail = true;
              break;
            }
        }
      if (fail)
        continue;
      for (int i = 0; i != 2; ++i)
        if (REG_P (operands[i]))
          {
            auto &row = values[i];
            auto c = classes[i];
            auto *group = regno_cost_classes[REGNO (operands[i])];
            int mem = c == NO_REGS ? 1 : ira_memory_move_cost[m][c][i] - allowed[i];
            row.mem_cost = std::min (row.mem_cost, (cost + mem) * frequency);
            for (int k = 0; k < group->num; ++k)
              {
                auto dest = group->classes[k];
                int price = ira_memory_move_cost[m][dest][i];
                if (c != NO_REGS)
                  price = i ? ira_may_move_in_cost[m][dest][c]
                            : ira_may_move_out_cost[m][c][dest];
                row.cost[k] = std::min (row.cost[k], (price + cost) * frequency);
              }
          }
    }
}

int main ()
{
  std::mt19937 rand (162054);
  for (int test = 0; test < 30000; ++test)
    {
      machine_mode mode = test & 1 ? DImode : SImode;
      const int scenario = test % 4;
      const int shape = (test / 2) % 4 + 1;
      unsigned mask = rand () | 1u;
      if (mode == DImode && scenario == 3)
        mask = (mask & ~1u) | 8u;
      frequency = 1 + int (rand () % 50000);
      vector_ok = rand () & 1;
      address_ok = rand () & 1;
      ira_register_move_cost[mode] = shape == 4;
      ira_reg_class_subunion[NO_REGS][GENERAL_REGS]
        = rand () % 3 ? GENERAL_REGS : OTHER_REGS;
      ira_reg_class_subunion[NO_REGS][VECTOR_REGS]
        = rand () % 3 ? VECTOR_REGS : NO_REGS;
      cost_classes groups[2];
      costs got[2] = {}, want[2] = {};
      for (int i = 0; i < 2; ++i)
        {
          groups[i].num = 1 + int (rand () % N_REG_CLASSES);
          for (int k = 0; k < N_REG_CLASSES; ++k)
            {
              groups[i].classes[k] = reg_class (rand () % N_REG_CLASSES);
              ira_memory_move_cost[mode][k][i] = rand () % 64;
              copy_values[i][k] = rand () % 32;
              for (int n = 0; n < N_REG_CLASSES; ++n)
                {
                  ira_may_move_out_cost[mode][k][n] = rand () % 64;
                  ira_may_move_in_cost[mode][k][n] = rand () % 64;
                }
              got[i].cost[k] = 1000000;
            }
          got[i].mem_cost = 1000000;
          want[i] = got[i];
          regno_cost_classes[i + 2] = groups + i;
          op_costs[i] = got + i;
        }
      node dst = {mode, shape == 2 || shape == 4 ? -1 : 2};
      node src = {mode, shape == 3 ? -1 : shape == 4 ? 1 : 3};
      rtx op[2] = {&dst, &src};
      rtx_insn insn = {123, SET, &dst, &src};
      machine_mode modes[] = {mode, mode};
      int memory[2] = {}, reference[2] = {};
      const char *constraints[] = {patterns[mode][0], patterns[mode][1]};
      auto sample = [&] (reg_class *pref = nullptr)
        {
          return igcc_move_costs (mode == DImode ? 28 : 18, 2, op, modes,
                                  constraints, &insn, pref, mask, memory);
        };
      reg_class pref = GENERAL_REGS;
      assert (!sample (&pref));
      for (bool *gate : {&flag_plugin_added, &flag_checking, &ira_dump_file,
                          &dump_file, &CHECKING_P, &GATHER_STATISTICS})
        {
          *gate = true;
          assert (!sample ());
          *gate = false;
        }
      constraints[0] = "=r";
      assert (!sample ());
      constraints[0] = patterns[mode][0];
      insn.from = &dst;
      assert (!sample ());
      insn.from = &src;
      if (shape != 4)
        expected (mode, mask, op, want, reference);
      assert (sample () == shape);
      assert (ira_register_move_cost[mode]);
      for (int i = 0; i < 2; ++i)
        {
          assert (memory[i] == reference[i]);
          assert (got[i].mem_cost == want[i].mem_cost);
          for (int k = 0; k < N_REG_CLASSES; ++k)
            assert (got[i].cost[k] == want[i].cost[k]);
        }
    }
}
