// SPDX-License-Identifier: GPL-3.0-or-later
// Research only for single operator toggles on a scalar, nonconstant LHS and
// a small integer RHS. This is not a general source-to-GIMPLE equivalence test.
struct Limit {
    bool applicable;
    tree_code op;
    HOST_WIDE_INT value;
    unsigned bits;
    bool uns;
};
Limit limits[Max];

bool constant(tree t) {
    STRIP_ANY_LOCATION_WRAPPER(t);
    return TREE_CODE(t)==INTEGER_CST;
}

void keep_limit(tree_code op,tree left,tree right) {
    if (op==EQ_EXPR || op==NE_EXPR || constant(left) || !constant(right)) return;
    tree type=TREE_TYPE(right);
    auto width=unsigned(TYPE_PRECISION(type));
    if (width!=32 && width!=64) return;
    STRIP_ANY_LOCATION_WRAPPER(right);
    if (TREE_OVERFLOW(right) || !tree_fits_shwi_p(right) || type!=TREE_TYPE(right)) return;
    HOST_WIDE_INT n=tree_to_shwi(right);
    // Stay away from zero, type boundaries and host-width truncation.
    if (n < -1000000 || n > 1000000 || (-2<n && n<2) || (TYPE_UNSIGNED(type) && n<0)) return;
    limits[total]={true,op,n,width,bool(TYPE_UNSIGNED(type))};
}

tree_code toggle(tree_code code) {
    switch (code) {
        case LE_EXPR: return LT_EXPR;
        case LT_EXPR: return LE_EXPR;
        case GE_EXPR: return GT_EXPR;
        case GT_EXPR: return GE_EXPR;
        default: check(false,"not ordered");
    }
    return ERROR_MARK;
}

// Scalar subset of the constant-magnitude canonicalization in gcc/match.pd.
Limit normalized(Limit k) {
    if (k.value>0 && (k.op==LT_EXPR || k.op==GE_EXPR)) {
        --k.value;
        k.op=k.op==LT_EXPR?LE_EXPR:GT_EXPR;
    } else if (k.value<0 && (k.op==GT_EXPR || k.op==LE_EXPR)) {
        ++k.value;
        k.op=k.op==GT_EXPR?GE_EXPR:LT_EXPR;
    }
    return k;
}

void rewrite(gimple *s,unsigned owner,expanded_location p,tree_code old,tree_code requested) {
    bool assign=is_gimple_assign(s);
    auto left=assign?gimple_assign_rhs1(s):gimple_cond_lhs(s);
    auto right=assign?gimple_assign_rhs2(s):gimple_cond_rhs(s);
    unsigned pos=Max;
    for (unsigned i=0;i<total;++i)
        if (nodes[i].key.same(owner,p)) {
            check(pos==Max,"more than one source");
            pos=i;
        }
    check(pos!=Max,"missing source");
    auto k=limits[pos];
    tree_code next=requested;
    if (old!=EQ_EXPR && old!=NE_EXPR && (k.applicable || constant(left) || constant(right))) {
        check(k.applicable && !constant(left) && TREE_CODE(right)==INTEGER_CST &&
              !TREE_OVERFLOW(right) && tree_fits_shwi_p(right) &&
              TYPE_PRECISION(TREE_TYPE(right))==k.bits && TYPE_UNSIGNED(TREE_TYPE(right))==k.uns &&
              toggle(old)==requested,"unsupported constant");
        auto current=normalized(k);
        check(tree_to_shwi(right)==current.value,"unexpected integer operand");
        bool invert=old!=current.op;
        check(!invert || invert_tree_comparison(current.op,false)==old,"unexpected branch");
        k.op=toggle(k.op);
        auto replacement=normalized(k);
        next=invert?invert_tree_comparison(replacement.op,false):replacement.op;
        check(next==old && replacement.value!=current.value,"not a boundary-only change");
        tree literal=build_int_cst(TREE_TYPE(right),replacement.value);
        check(tree_fits_shwi_p(literal) && tree_to_shwi(literal)==replacement.value,"literal truncation");
        if (assign) gimple_assign_set_rhs2(s,literal);
        else gimple_cond_set_rhs(as_a<gcond *>(s),literal);
        auto output=open_file("adjusted","wx");
        fprintf(output,"%d %d %s %lld\n",p.line,p.column,get_tree_code_name(next),
                (long long)replacement.value);
        check(!ferror(output) && !fclose(output),"rewritten value");
    }
    if (assign) gimple_assign_set_rhs_code(s,next);
    else gimple_cond_set_code(as_a<gcond *>(s),next);
}
