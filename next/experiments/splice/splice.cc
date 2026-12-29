// SPDX-License-Identifier: GPL-3.0-or-later
// Research-only: execute isolated C++ change probes on a controlled source.
// No result is accepted without a normal full compilation by the test harness.
#include <cerrno>
#include <cstdio>
#include <cstring>
#include <sys/resource.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>
#include "gcc-plugin.h"
#include "plugin-version.h"
#include "tree.h"
#include "tree-pass.h"
#include "gimple.h"
#include "gimple-iterator.h"
#include "output.h"

int plugin_is_GPL_compatible;

namespace {
void check(bool ok,const char *why) {
    if (!ok) {
        fprintf(stderr,"igcc splice refused: %s\n",why);
        _Exit(125);
    }
}

#include "pause.inc"

const char *folder;
FILE *early,*events;
tree observing;
bool probe;
unsigned index_,remaining;
long entry;
bool affected;

FILE *open_file(const char *name,const char *mode) {
    char path[1024];
    int n=snprintf(path,sizeof(path),"%s/%s",folder,name);
    check(n>0 && n<int(sizeof(path)),"path");
    auto stream=fopen(path,mode);
    check(stream!=nullptr,name);
    return stream;
}

struct Key {
    unsigned uid;
    int line,column;
    bool same(unsigned owner,expanded_location p) const {
        return owner==uid && p.line==line && p.column==column;
    }
};

struct Node {
    Key key;
    unsigned declaration;
    const char *code;
    unsigned emitted;
};

// No pointer survives a callback or is shared between independent compiler processes.
constexpr unsigned Max=4096;
Node nodes[Max];
unsigned total;
Key targets[16];
unsigned ntargets;
unsigned observed;

bool real(location_t loc,expanded_location &p) {
    if (loc==UNKNOWN_LOCATION || linemap_location_from_macro_expansion_p(line_table,loc)) return false;
    p=expand_location(loc);
    return p.file && p.column>0 && p.line>0 && !strcmp(p.file,main_input_filename);
}

bool comparable(enum tree_code c) {
    switch (c) {
        case LE_EXPR: case LT_EXPR: case GE_EXPR: case GT_EXPR: case EQ_EXPR: case NE_EXPR: return true;
        default: return false;
    }
}

bool integers(tree a,tree b) {
    return a && b && TREE_TYPE(a) && TREE_TYPE(b) && TREE_CODE(TREE_TYPE(a))==INTEGER_TYPE
        && TREE_CODE(TREE_TYPE(b))==INTEGER_TYPE && TYPE_PRECISION(TREE_TYPE(a))==TYPE_PRECISION(TREE_TYPE(b))
        && TYPE_UNSIGNED(TREE_TYPE(a))==TYPE_UNSIGNED(TREE_TYPE(b));
}

bool named(tree t) {
    return t && TREE_CODE(t)==VAR_DECL && DECL_NAME(t) && TREE_TYPE(t)
        && TREE_CODE(TREE_TYPE(t))==RECORD_TYPE && (TREE_STATIC(t) || DECL_EXTERNAL(t));
}

// A record-valued return must refer to precisely one named, non-local object.
void member(tree t,tree &out,bool &ambiguous,unsigned level=0) {
    if (!t || ambiguous) return;
    if (named(t)) {
        if (out && out!=t) ambiguous=true;
        out=t;
        return;
    }
    if (!EXPR_P(t)) return;
    if (level>=12 || TREE_OPERAND_LENGTH(t)>10) {
        ambiguous=true;
        return;
    }
    for (int i=0;i<TREE_OPERAND_LENGTH(t);++i)
        member(TREE_OPERAND(t,i),out,ambiguous,level+1);
}

tree inspect(tree *tp,int *walk,void *) {
    tree t=*tp;
    if (TYPE_P(t) || DECL_P(t)) *walk=0;
    auto code=TREE_CODE(t);
    if (code!=RETURN_EXPR && !comparable(code)) return NULL_TREE;
    expanded_location p{};
    if (!real(EXPR_LOCATION(t),p)) return NULL_TREE;
    unsigned uid=DECL_UID(observing);
    if (probe) {
        bool wanted=false;
        for (unsigned i=0;i<ntargets;++i) wanted|=targets[i].same(uid,p);
        if (!wanted) return NULL_TREE;
    }
    tree ref=nullptr;
    if (code==RETURN_EXPR) {
        bool ambiguous=false;
        member(TREE_OPERAND(t,0),ref,ambiguous);
        if (ambiguous || !ref) return NULL_TREE;
    } else if (!integers(TREE_OPERAND(t,0),TREE_OPERAND(t,1))) return NULL_TREE;
    const char *id=ref ? IDENTIFIER_POINTER(DECL_NAME(ref)) : get_tree_code_name(code);
    check(total<Max && strlen(id)<256,"candidate count or name");
    const unsigned decl=ref ? DECL_UID(ref) : 0;
    nodes[total++]={{uid,p.line,p.column},decl,get_tree_code_name(code),0};
    fprintf(early,"%u %d %d %s %u %s\n",uid,p.line,p.column,get_tree_code_name(code),decl,id);
    return NULL_TREE;
}

void parse(void *arg,void *) {
    if (started) return;
    observing=static_cast<tree>(arg);
    auto p=expand_location(DECL_SOURCE_LOCATION(observing));
    if (!p.file || strcmp(p.file,main_input_filename) || !DECL_SAVED_TREE(observing)) return;
    if (probe) {
        unsigned mask=0;
        for (unsigned i=0;i<ntargets;++i)
            if (targets[i].uid==DECL_UID(observing)) mask|=1u<<i;
        if (!mask) return;
        observed|=mask;
    }
    walk_tree_without_duplicates(&DECL_SAVED_TREE(observing),inspect,nullptr);
    if (probe && observed==((1u<<ntargets)-1)) {
        check(!ferror(early) && !fclose(early) && !fflush(stderr),"C++ observations");
        // A separate -S invocation. Never emit a usable partial object.
        _Exit(0);
    }
    observing=nullptr;
}

struct Edit {
    Key key;
    unsigned expected,previous,next;
    int old_code,new_code;
    bool seen;
};
Edit edits[16];
unsigned nedits;

void request() {
    auto stream=open_file("request","rb");
    auto &count=probe?ntargets:nedits;
    check(fscanf(stream,"%u",&count)==1 && count>=1 && count<=16,"request size");
    for (unsigned i=0;i<count;++i) {
        auto &e=edits[i];
        auto &k=probe?targets[i]:e.key;
        check(fscanf(stream,"%u %d %d",&k.uid,&k.line,&k.column)==3 &&
              k.uid && k.line>0 && k.column>0,"location");
        if (probe) continue;
        check(fscanf(stream,"%u %u %u %d %d",&e.expected,&e.previous,&e.next,&e.old_code,&e.new_code)==5
              && e.expected>0 && e.expected<=1000000,"selection");
        if (!e.previous) {
            check(!e.next && e.old_code>=0 && e.old_code<MAX_TREE_CODES
                  && e.new_code>=0 && e.new_code<MAX_TREE_CODES && e.old_code!=e.new_code
                  && comparable(tree_code(e.old_code)) && comparable(tree_code(e.new_code)),"predicate");
        } else check(e.next && e.next!=e.previous && !e.old_code && !e.new_code,"record value");
    }
    check(fgetc(stream)=='\n' && fgetc(stream)==EOF && !ferror(stream) && !fclose(stream),"trailing request");
    remaining=count;
}

tree value_in_function(tree old,unsigned uid) {
    tree result=nullptr;
    basic_block bb;
    FOR_EACH_BB_FN(bb,cfun) {
        for (auto it=gsi_start_bb(bb);!gsi_end_p(it);gsi_next(&it)) {
            auto stmt=gsi_stmt(it);
            if (!is_gimple_assign(stmt) || gimple_assign_rhs_code(stmt)!=VAR_DECL) continue;
            tree var=gimple_assign_rhs1(stmt);
            if (named(var) && DECL_UID(var)==uid && TREE_TYPE(var)==TREE_TYPE(old) &&
                DECL_CONTEXT(var)==DECL_CONTEXT(old) && !TREE_THIS_VOLATILE(var)) {
                check(!result || var==result,"different object");
                result=var;
            }
        }
    }
    check(result && result!=old && !TREE_THIS_VOLATILE(old),"new object is not already read by this function");
    return result;
}

void inspect_statement(gimple *s) {
    if (!is_gimple_assign(s) && gimple_code(s)!=GIMPLE_COND) return;
    expanded_location p{};
    if (!real(gimple_location(s),p)) return;
    const auto owner=DECL_UID(current_function_decl);
    const bool assign=is_gimple_assign(s);
    const auto c=assign?gimple_assign_rhs_code(s):gimple_cond_code(s);
    auto a=assign?gimple_assign_rhs1(s):gimple_cond_lhs(s);
    unsigned decl=0;
    if (c==VAR_DECL && named(a)) decl=DECL_UID(a);
    else if (!comparable(c) || !integers(a,assign?gimple_assign_rhs2(s):gimple_cond_rhs(s))) return;
    if (!edited) {
        for (unsigned i=0;i<total;++i) {
            Node &x=nodes[i];
            if (x.key.same(owner,p) && x.declaration==decl) {
                ++x.emitted;
                fprintf(events,"G %u %d %d %u %u %s %d\n",owner,p.line,p.column,index_,decl,
                        get_tree_code_name(c),int(c));
                affected=true;
            }
        }
        return;
    }
    for (unsigned i=0;i<nedits;++i) {
        auto &e=edits[i];
        if (!e.key.same(owner,p)) continue;
        check(!e.seen && e.expected==index_ && e.previous==decl && remaining>0,"inconsistent match");
        if (decl) {
            check(assign && gimple_num_ops(s)==2,"record assignment");
            gimple_assign_set_rhs1(s,value_in_function(a,e.next));
        } else {
            check(e.old_code==int(c),"unexpected comparison");
            if (assign) gimple_assign_set_rhs_code(s,tree_code(e.new_code));
            else gimple_cond_set_code(as_a<gcond *>(s),tree_code(e.new_code));
        }
        affected=e.seen=true;
        --remaining;
    }
}

void begin() {
    if (!started) {
        check(!probe && !ferror(early) && !fclose(early),"incomplete semantic pass");
        pause_before_expansion();
        events=open_file(edited?"delta":"offsets","wx");
        if (edited) request();
        else fprintf(events,"C %d %d %d %d %d %d\n",int(LT_EXPR),int(LE_EXPR),int(GT_EXPR),
                     int(GE_EXPR),int(EQ_EXPR),int(NE_EXPR));
    }
    ++index_;
    affected=false;
    entry=ftell(asm_out_file);
    check(entry>=0,"start of function");
    auto p=expand_location(DECL_SOURCE_LOCATION(current_function_decl));
    if (!p.file || strcmp(p.file,main_input_filename)) return;
    basic_block bb;
    FOR_EACH_BB_FN(bb,cfun)
        for (auto it=gsi_start_bb(bb);!gsi_end_p(it);gsi_next(&it))
            inspect_statement(gsi_stmt(it));
}

void finish_body() {
    if (!affected) return;
    auto stop=ftell(asm_out_file);
    check(stop>entry,"empty body");
    fprintf(events,"F %u %ld %ld\n",index_,entry,stop);
    if (edited && !remaining) {
        check(!ferror(events) && !fclose(events),"partial events");
        check(fputs("\n\t.error \"incomplete igcc experiment output\"\n",asm_out_file)>=0 &&
              !fflush(asm_out_file) && !ferror(asm_out_file) && !fflush(stderr),"partial assembly");
        _Exit(0);
    }
}

void gate(void *arg,void *) {
    if (!*static_cast<bool *>(arg)) return;
    if (!strcmp(current_pass->name,"expand")) begin();
    else if (!strcmp(current_pass->name,"*clean_state")) finish_body();
}

void done(void *,void *) {
    check(started && index_ && !probe && !edited,"unmatched compiler request");
    fprintf(events,"E %u\n",index_);
    check(!ferror(events) && !fclose(events),"close offsets");
}
}

int plugin_init(plugin_name_args *info,plugin_gcc_version *v) {
    if (!plugin_default_version_check(v,&gcc_version) || info->argc!=1 || !info->argv[0].value ||
        info->argv[0].value[0]!='/' || (strcmp(info->argv[0].key,"base") &&
                                       strcmp(info->argv[0].key,"probe"))) return 1;
    folder=xstrdup(info->argv[0].value);
    probe=!strcmp(info->argv[0].key,"probe");
    if (probe) request();
    early=open_file(probe?"result":"facts","wx");
    register_callback(info->base_name,PLUGIN_PRE_GENERICIZE,parse,nullptr);
    register_callback(info->base_name,PLUGIN_OVERRIDE_GATE,gate,nullptr);
    register_callback(info->base_name,PLUGIN_FINISH_UNIT,done,nullptr);
    return 0;
}
