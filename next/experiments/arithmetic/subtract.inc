// SPDX-License-Identifier: GPL-3.0-or-later
// One signed, ordered comparison with a nonthrowing right-hand call.
// The dispatch site already required a unique source key and old predicate.
bool subtracts_one[Max];

bool original_subtraction(tree_code op,tree a,tree b) {
    STRIP_ANY_LOCATION_WRAPPER(a);
    STRIP_ANY_LOCATION_WRAPPER(b);
    if (op!=LT_EXPR || !CONVERT_EXPR_CODE_P(TREE_CODE(a)) || TREE_CODE(b)!=MINUS_EXPR
        || TREE_TYPE(a)!=TREE_TYPE(b) || !TYPE_OVERFLOW_UNDEFINED(TREE_TYPE(b))) return false;
    tree rhs=TREE_OPERAND(b,1);
    tree call=TREE_OPERAND(b,0);
    STRIP_ANY_LOCATION_WRAPPER(rhs);
    STRIP_ANY_LOCATION_WRAPPER(call);
    return TREE_CODE(call)==CALL_EXPR && TREE_CODE(rhs)==INTEGER_CST &&
           !TREE_OVERFLOW(rhs) && integer_onep(rhs);
}

bool prior(gimple *a,gimple *b) {
    if (gimple_bb(a)!=gimple_bb(b)) return false;
    auto it=gsi_for_stmt(b);
    gsi_prev(&it);
    return !gsi_end_p(it) && gsi_stmt(it)==a;
}

void simplify_subtraction(gimple *s,tree a,tree b,tree_code old,tree_code requested) {
    // x < f()-1 is being edited to x <= f()-1. With undefined signed
    // overflow, the new form is f() > x. Never infer this under -fwrapv.
    check(is_gimple_assign(s) && old==LT_EXPR && requested==LE_EXPR &&
          TREE_CODE(a)==SSA_NAME && TREE_CODE(b)==SSA_NAME &&
          TREE_TYPE(a)==TREE_TYPE(b) && TYPE_OVERFLOW_UNDEFINED(TREE_TYPE(b)),
          "shape of ordered subtraction");
    auto cast=SSA_NAME_DEF_STMT(a);
    auto sum=SSA_NAME_DEF_STMT(b);
    check(cast && sum && is_gimple_assign(cast) && is_gimple_assign(sum) &&
          CONVERT_EXPR_CODE_P(gimple_assign_rhs_code(cast)) &&
          gimple_assign_rhs_code(sum)==PLUS_EXPR &&
          integer_minus_onep(gimple_assign_rhs2(sum)) && prior(sum,s),"offset or conversion");
    tree value=gimple_assign_rhs1(sum);
    tree x=gimple_assign_rhs1(cast);
    check(TREE_CODE(value)==SSA_NAME && TREE_CODE(x)==SSA_NAME &&
          TREE_TYPE(value)==TREE_TYPE(b) && TREE_CODE(TREE_TYPE(x))==INTEGER_TYPE &&
          TYPE_PRECISION(TREE_TYPE(x))<TYPE_PRECISION(TREE_TYPE(a)),"unexpected operands");
    auto call=SSA_NAME_DEF_STMT(value);
    check(call && is_gimple_call(call) && gimple_call_nothrow_p(as_a<gcall *>(call))
          && prior(cast,call) && prior(call,sum),"expected adjacent pure conversion and call");
    check(has_single_use(a) && has_single_use(b) && has_single_use(value),"extra users");
    // The conversion is a pure widening of an existing SSA integer. The
    // updated comparison has the opposite operand order in a fresh compile.
    auto old_cast=gsi_for_stmt(cast);
    auto here=gsi_for_stmt(s);
    gsi_move_before(&old_cast,&here);
    gimple_assign_set_rhs_code(s,GT_EXPR);
    gimple_assign_set_rhs1(s,value);
    gimple_assign_set_rhs2(s,a);
    update_stmt(s);
    check(has_zero_uses(b),"remaining offset references");
    auto offset=gsi_for_stmt(sum);
    check(!gsi_remove(&offset,true),"unexpected EH edge");
    release_defs(sum);
    auto out=open_file("subtraction","wx");
    fputs("integer-call-compare\n",out);
    check(!ferror(out) && !fclose(out),"offset proof");
}
