// SPDX-License-Identifier: GPL-3.0-or-later
// Tiny stand-in for the fields consulted by the early return in pt.cc.
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <cstring>
using tsubst_flags_t = unsigned;
enum { tf_dguide = 8, TYPE_UNQUALIFIED = 0 };
enum kind { TREE_VEC, TEMPLATE_TYPE_PARM, VALUE, TYPE, PACK, ERROR };
struct node
{
  kind code;
  int length{}, level{}, index{}, quals{};
  bool alias{};
  node *type{}, *elements[2]{};
};
using tree = node *;
node err{ERROR}, other{TYPE};
tree error_mark_node=&err, unknown_type_node=&other;
bool modules;
bool modules_p () {return modules;}
bool typedef_variant_p (tree t) {return t->alias;}
#define NULL_TREE nullptr
#define TREE_CODE(t) ((t)->code)
#define TREE_VEC_LENGTH(t) ((t)->length)
#define TREE_VEC_ELT(t,i) ((t)->elements[i])
#define TREE_TYPE(t) ((t)->type)
#define TYPE_QUALS(t) ((t)->quals)
#define TEMPLATE_TYPE_LEVEL(t) ((t)->level)
#define TEMPLATE_TYPE_IDX(t) ((t)->index)
#define TMPL_ARGS_HAVE_MULTIPLE_LEVELS(t) \
  ((t)->length && (t)->elements[0] && (t)->elements[0]->code==TREE_VEC)
#define TYPE_P(t) ((t)->code==TYPE || (t)->code==PACK || (t)->code==TEMPLATE_TYPE_PARM)
#define ARGUMENT_PACK_P(t) ((t)->code==PACK)
#include "parameter.inc"

int main()
{
  node first{TYPE}, qualified{TYPE}, pack{PACK}, value{VALUE}, parm{TEMPLATE_TYPE_PARM};
  qualified.quals=3;
  node flat{TREE_VEC}, inner{TREE_VEC}, multiple{TREE_VEC};
  flat.length=2; flat.elements[0]=&first; flat.elements[1]=&qualified;
  inner.length=1; inner.elements[0]=&qualified;
  multiple.length=2; multiple.elements[0]=&flat; multiple.elements[1]=&inner;
  auto test=[&](tree args) { return igcc_plain_argument(&parm,args,0); };
  assert(!test(&flat));
  parm.level=1;
  assert(!test(nullptr) && !test(&value) && test(&flat)==&first);
  parm.index=1;
  assert(test(&flat)==&qualified);
  assert(!igcc_plain_argument(&parm,&flat,tf_dguide));
  modules=true; assert(!test(&flat)); modules=false;
  parm.alias=true; assert(!test(&flat)); parm.alias=false;
  parm.quals=2; assert(!test(&flat)); parm.quals=0;
  parm.type=&err; assert(!test(&flat));
  parm.type=&other; assert(!test(&flat)); parm.type=nullptr;
  parm.index=2; assert(!test(&flat));
  parm.index=-1; assert(!test(&flat));
  parm.index=0;
  assert(test(&multiple)==(igcc_subst==SUBST_FLAT ? nullptr : &first));
  parm.level=2;
  assert(!test(&flat));
  assert(test(&multiple)==(igcc_subst==SUBST_FLAT ? nullptr : &qualified));
  inner.length=0; assert(!test(&multiple)); inner.length=1;
  multiple.elements[1]=nullptr; assert(!test(&multiple));
  multiple.elements[1]=&value; assert(!test(&multiple));
  parm.level=3; assert(!test(&multiple));
  parm.level=1;
  flat.elements[0]=nullptr; assert(!test(&flat));
  flat.elements[0]=&pack; assert(!test(&flat));
  flat.elements[0]=&err; assert(!test(&flat));
  flat.elements[0]=&value; assert(!test(&flat));
}
