// SPDX-License-Identifier: GPL-3.0-or-later
// A narrowly typed C++20 rewrite. We only invert the result of an existing
// equality call. An independently selected operator!= must go back to GCC.
namespace bool_call {
constexpr int N = 97;
struct Arguments {
    unsigned parameter;
    int column;
    char left[N], right[N];
};
static Arguments args[Max];

static bool identifier(const char *s, size_t n) {
    if (!s || !n || n >= N) return false;
    for (size_t i = 0; i < n; ++i) {
        const char c = s[i];
        if (!(c == '_' || ('A' <= c && c <= 'Z') || ('a' <= c && c <= 'z')
              || (i && '0' <= c && c <= '9'))) return false;
    }
    return true;
}

// Only a reference parameter and an ordinary narrow literal are eligible.
// Conversions involving any other expression or any temporary are refused.
static bool operands(tree left, tree right, Arguments &a, bool lowered) {
    if (!left || !right) return false;
    if (lowered) {
        if (TREE_CODE(left) != SSA_NAME || !SSA_NAME_IS_DEFAULT_DEF(left)) return false;
        left = SSA_NAME_VAR(left);
    } else {
        for (int i = 0; i < 3 && left
             && (TREE_CODE(left) == NOP_EXPR || TREE_CODE(left) == CONVERT_EXPR); ++i)
            left = TREE_OPERAND(left, 0);
        if (TREE_CODE(right) != NOP_EXPR) return false;
        right = TREE_OPERAND(right, 0);
    }
    if (!left || TREE_CODE(left) != PARM_DECL || !DECL_NAME(left) || DECL_ARTIFICIAL(left)
        || !TREE_TYPE(left) || TREE_CODE(TREE_TYPE(left)) != REFERENCE_TYPE
        || TREE_CODE(TREE_TYPE(TREE_TYPE(left))) != RECORD_TYPE
        || TYPE_VOLATILE(TREE_TYPE(TREE_TYPE(left))) || TREE_THIS_VOLATILE(left)
        || !right || TREE_CODE(right) != ADDR_EXPR) return false;
    tree text = TREE_OPERAND(right, 0);
    if (!text || TREE_CODE(text) != STRING_CST || TREE_STRING_LENGTH(text) < 2
        || TREE_STRING_LENGTH(text) > N || TREE_CODE(TREE_TYPE(text)) != ARRAY_TYPE
        || TYPE_MAIN_VARIANT(TREE_TYPE(TREE_TYPE(text))) != char_type_node) return false;
    const auto size = TREE_STRING_LENGTH(text)-1;
    tree id = DECL_NAME(left);
    if (!identifier(IDENTIFIER_POINTER(id), IDENTIFIER_LENGTH(id))
        || !identifier(TREE_STRING_POINTER(text), size) || TREE_STRING_POINTER(text)[size]) return false;
    a.parameter = DECL_UID(left);
    memcpy(a.left, IDENTIFIER_POINTER(id), IDENTIFIER_LENGTH(id));
    a.left[IDENTIFIER_LENGTH(id)] = 0;
    memcpy(a.right, TREE_STRING_POINTER(text), size+1);
    return true;
}

static bool callee(tree f) {
    return f && TREE_CODE(f) == FUNCTION_DECL && DECL_NAME(f) && DECL_LANG_SPECIFIC(f)
        && DECL_OVERLOADED_OPERATOR_P(f) && DECL_OVERLOADED_OPERATOR_IS(f, EQ_EXPR)
        && !DECL_VIRTUAL_P(f) && !DECL_IMMEDIATE_FUNCTION_P(f)
        && TREE_CODE(TREE_TYPE(f)) == FUNCTION_TYPE && TREE_TYPE(TREE_TYPE(f)) == boolean_type_node;
}

static void observe(tree stmt) {
    expanded_location loc{}, op{}, call{};
    if (cxx_dialect < cxx20 || !real(EXPR_LOCATION(stmt), loc)
        || !DECL_LANG_SPECIFIC(observing) || DECL_TEMPLATE_INSTANTIATION(observing)
        || IF_STMT_CONSTEXPR_P(stmt) || IF_STMT_CONSTEVAL_P(stmt)) return;
    const unsigned uid = DECL_UID(observing);
    if (probe) {
        bool wanted = false;
        for (unsigned i = 0; i < ntargets; ++i) wanted |= targets[i].same(uid, loc);
        if (!wanted) return;
    }
    tree t = IF_COND(stmt);
    if (!t || TREE_CODE(t) != CLEANUP_POINT_EXPR || TREE_TYPE(t) != boolean_type_node) return;
    t = TREE_OPERAND(t, 0);
    if (!t || !real(EXPR_LOCATION(t), op) || op.line != loc.line || TREE_TYPE(t) != boolean_type_node)
        return;
    const bool negated = TREE_CODE(t) == TRUTH_NOT_EXPR;
    if (negated != probe) return;
    if (negated) t = TREE_OPERAND(t, 0);
    if (!t || TREE_CODE(t) != CALL_EXPR || !CALL_EXPR_OPERATOR_SYNTAX(t) || CALL_EXPR_REVERSE_ARGS(t)
        || TREE_TYPE(t) != boolean_type_node || call_expr_nargs(t) != 2
        || !real(EXPR_LOCATION(t), call) || call.line != loc.line
        || call.column != op.column + (negated ? 3 : 0)) return;
    tree fn = get_callee_fndecl(t);
    Arguments info{};
    if (!callee(fn) || !operands(CALL_EXPR_ARG(t, 0), CALL_EXPR_ARG(t, 1), info, false)
        || op.column != loc.column + int(strlen(info.left)) + 5) return;
    check(total < Max, "boolean candidate count");
    info.column = op.column;
    args[total] = info;
    const char *code = negated ? "negated_eq_call" : "eq_call";
    const unsigned target = DECL_UID(fn);
    nodes[total++] = {{uid, loc.line, loc.column}, target, code, 0};
    // These names stay inside the private, short-lived worker directory.
    check(fprintf(early, "%u %d %d %s %u %d.%u.%s.%s\n", uid, loc.line, loc.column, code,
                  target, info.column, info.parameter, info.left, info.right) > 0, "boolean fact");
}

static bool unique_use(tree value, gimple *expected) {
    use_operand_p use{};
    gimple *user{};
    return single_imm_use(value, &use, &user) && user == expected;
}

static gimple *copy_of_result(gimple *branch, const Node &n, const Arguments &a) {
    if (!gimple_in_ssa_p(cfun) || !ssa_operands_active(cfun)
        || gimple_cond_code(branch) != NE_EXPR || !integer_zerop(gimple_cond_rhs(branch))) return nullptr;
    tree result = gimple_cond_lhs(branch);
    if (TREE_CODE(result) != SSA_NAME || TREE_TYPE(result) != boolean_type_node
        || SSA_NAME_IS_DEFAULT_DEF(result) || !unique_use(result, branch)) return nullptr;
    gimple *copy = SSA_NAME_DEF_STMT(result);
    if (!is_gimple_assign(copy) || gimple_assign_rhs_code(copy) != SSA_NAME
        || gimple_num_ops(copy) != 2 || gimple_assign_lhs(copy) != result
        || gimple_bb(copy) != gimple_bb(branch)) return nullptr;
    tree value = gimple_assign_rhs1(copy);
    if (TREE_CODE(value) != SSA_NAME || TREE_TYPE(value) != boolean_type_node
        || SSA_NAME_IS_DEFAULT_DEF(value) || !unique_use(value, copy)) return nullptr;
    gimple *call = SSA_NAME_DEF_STMT(value);
    if (!is_gimple_call(call) || gimple_call_internal_p(call)
        || gimple_call_num_args(call) != 2 || gimple_call_lhs(call) != value) return nullptr;
    // A throwing equality operator may end a block. Its result still has
    // exactly one direct use, and no PHI is permitted in this path.
    tree f = gimple_call_fndecl(call);
    expanded_location p{}, q{};
    Arguments actual{};
    if (!callee(f) || DECL_UID(f) != n.declaration
        || !real(gimple_location(call), p) || !real(gimple_location(copy), q)
        || p.line != n.key.line || q.line != n.key.line || p.column != a.column || q.column != a.column
        || !operands(gimple_call_arg(call,0), gimple_call_arg(call,1), actual, true)
        || actual.parameter != a.parameter || strcmp(actual.left, a.left) || strcmp(actual.right, a.right))
        return nullptr;
    return copy;
}

static void lower(gimple *stmt, expanded_location p, unsigned owner) {
    for (unsigned i = 0; i < total; ++i) {
        Node &n = nodes[i];
        if (!n.key.same(owner, p) || strcmp(n.code, "eq_call")) continue;
        if (!edited) {
            if (!copy_of_result(stmt, n, args[i])) continue;
            ++n.emitted;
            check(fprintf(events, "G %u %d %d %u %u eq_copy %d\n", owner, p.line, p.column,
                          index_, n.declaration, int(SSA_NAME)) > 0, "boolean lowering");
            affected = true;
            continue;
        }
        for (unsigned j = 0; j < nedits; ++j) {
            Edit &e = edits[j];
            if (!e.key.same(owner, p)) continue;
            check(!e.seen && remaining && e.expected == index_ && e.previous == n.declaration
                  && e.next == e.previous && e.old_code == -1 && e.new_code == -2,
                  "boolean request");
            gimple *copy = copy_of_result(stmt, n, args[i]);
            check(copy, "boolean shape");
            // Both forms use the same single operand. No change to SSA
            // names, use lists, call target or control-flow graph.
            gimple_assign_set_rhs_code(copy, BIT_NOT_EXPR);
            affected = e.seen = true;
            --remaining;
        }
    }
}
} // namespace bool_call
