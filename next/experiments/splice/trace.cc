// SPDX-License-Identifier: GPL-3.0-or-later
// Observe two compilation stages on a pinned input, without changing GCC trees.
#include <cstdio>
#include <cstring>
#include <ctime>
#include "gcc-plugin.h"
#include "plugin-version.h"
#include "tree.h"
#include "tree-pass.h"
#include "gimple.h"
#include "gimple-iterator.h"

int plugin_is_GPL_compatible;

namespace {
FILE *events;
unsigned index_;
tree observing;
timespec start;

long ms() {
    timespec now{};
    clock_gettime(CLOCK_MONOTONIC, &now);
    return (now.tv_sec-start.tv_sec)*1000 + (now.tv_nsec-start.tv_nsec)/1000000;
}

bool relevant(expanded_location here) {
    return (here.line==403 || (here.line>=505 && here.line<=512))
        && here.file && !strcmp(main_input_filename, here.file);
}

void operand(tree x, int depth=0) {
    if (!x) return;
    auto code=TREE_CODE(x);
    fprintf(events," %s",get_tree_code_name(code));
    if (TREE_TYPE(x)) fprintf(events,":%s",get_tree_code_name(TREE_CODE(TREE_TYPE(x))));
    if (code==INTEGER_CST && tree_fits_shwi_p(x))
        fprintf(events,"=%lld", (long long)tree_to_shwi(x));
    if (!depth && (code==INIT_EXPR || code==MODIFY_EXPR || code==CONST_DECL
                    || code==NON_LVALUE_EXPR || code==NOP_EXPR || code==VIEW_CONVERT_EXPR)) {
        tree rhs=code==CONST_DECL ? DECL_INITIAL(x) :
                 TREE_OPERAND(x,code==INIT_EXPR || code==MODIFY_EXPR ? 1:0);
        operand(rhs,depth+1);
    }
}

tree expression(tree *tp,int *walk,void *) {
    tree t=*tp;
    if (TYPE_P(t) || DECL_P(t)) *walk=0;
    if (!EXPR_P(t)) return NULL_TREE;
    auto p=expand_location(EXPR_LOCATION(t));
    if (relevant(p)) {
        fprintf(events,"P %ld %u %d %d %s",ms(),DECL_UID(observing),
                p.line,p.column,get_tree_code_name(TREE_CODE(t)));
        for (int i=0;i<TREE_OPERAND_LENGTH(t) && i<3;++i) operand(TREE_OPERAND(t,i));
        fputc('\n',events);
    }
    return NULL_TREE;
}

void parse(void *arg,void *) {
    observing=static_cast<tree>(arg);
    auto p=expand_location(DECL_SOURCE_LOCATION(observing));
    if (p.file && !strcmp(p.file,main_input_filename) && DECL_SAVED_TREE(observing))
        walk_tree_without_duplicates(&DECL_SAVED_TREE(observing),expression,nullptr);
    observing=nullptr;
}

void before(void *,void *) {
    if (strcmp(current_pass->name,"expand")) return;
    ++index_;
    if (index_==1) fprintf(events,"B %ld\n",ms());
    auto src=expand_location(DECL_SOURCE_LOCATION(current_function_decl));
    if (!src.file || strcmp(src.file,main_input_filename)) return;
    basic_block bb;
    FOR_EACH_BB_FN(bb,cfun) {
        for (auto it=gsi_start_bb(bb); !gsi_end_p(it); gsi_next(&it)) {
            auto s=gsi_stmt(it);
            auto p=expand_location(gimple_location(s));
            if (!relevant(p)) continue;
            fprintf(events,"G %ld %u %d %d %u ",ms(),DECL_UID(current_function_decl),
                    p.line,p.column,index_);
            if (is_gimple_assign(s)) {
                fprintf(events,"assign %s",get_tree_code_name(gimple_assign_rhs_code(s)));
                operand(gimple_assign_lhs(s));
                operand(gimple_assign_rhs1(s));
                if (gimple_num_ops(s)>2) operand(gimple_assign_rhs2(s));
            } else if (gimple_code(s)==GIMPLE_COND) {
                fprintf(events,"cond %s",get_tree_code_name(gimple_cond_code(s)));
                operand(gimple_cond_lhs(s));
                operand(gimple_cond_rhs(s));
            } else fprintf(events,"other %d",int(gimple_code(s)));
            fputc('\n',events);
        }
    }
}

void done(void *,void *) {
    fprintf(events,"E %ld %u\n",ms(),index_);
    fclose(events);
}
}

int plugin_init(plugin_name_args *info,plugin_gcc_version *v) {
    if (!plugin_default_version_check(v,&gcc_version) || info->argc!=1 ||
        strcmp(info->argv[0].key,"log") || !info->argv[0].value) return 1;
    events=fopen(info->argv[0].value,"wx");
    if (!events) return 1;
    clock_gettime(CLOCK_MONOTONIC,&start);
    register_callback(info->base_name,PLUGIN_PRE_GENERICIZE,parse,nullptr);
    register_callback(info->base_name,PLUGIN_PASS_EXECUTION,before,nullptr);
    register_callback(info->base_name,PLUGIN_FINISH_UNIT,done,nullptr);
    return 0;
}
