// SPDX-License-Identifier: GPL-3.0-or-later
// Research probe for igcc 16.2. Never use its partial assembly as a real compiler output.
#include <cstdio>
#include <cstring>
#include <vector>
#include "gcc-plugin.h"
#include "plugin-version.h"
#include "tree.h"
#include "tree-pass.h"
#include "tree-cfg.h"
#include "tree-pretty-print.h"
#include "rtl.h"
#include "memmodel.h"
#include "emit-rtl.h"
#include "output.h"
#include "cgraph.h"

int plugin_is_GPL_compatible;

namespace {
struct Frame {
    unsigned int size;
    int first, next;
    unsigned int index;
    long from, to;
    int first_uid, next_uid;
    int entry_nothrow, exit_nothrow;
    unsigned int align_needed, preferred;
};

FILE *state, *events;
bool replay, allow_continue, ordinary, skipped;
unsigned index_, changed;
bool skip, replacement;
Frame current;
char *data;
size_t size;
std::vector<char> baseline;

void check(bool ok, const char *why) {
    if (!ok) {
        fprintf(stderr, "igcc experiment refused at %u: %s\n", index_, why);
        _Exit(125);
    }
}

// Until the first skipped pass the entire real output is still available.
// Stop observing and finish the same GCC process. Once any function was
// skipped a refusal always discards the partial output and requires a retry.
bool consistent(bool ok, const char *why) {
    if (ok) return true;
    check(allow_continue && !skipped, why);
    ordinary = true;
    free(data);
    data = nullptr;
    size = 0;
    check(!fflush(events) && !ftruncate(fileno(events), 0) && !fseek(events, 0, SEEK_SET),
          "reset events");
    fprintf(events, "continued %u %s\n", index_, why);
    return false;
}

void begin() {
    FILE *capture = open_memstream(&data, &size);
    check(capture, "stream");
    dump_function_header(capture, current_function_decl, TDF_NONE);
    dump_function_to_file(current_function_decl, capture, TDF_NONE);
    check(!ferror(capture) && !fclose(capture) && size && size < (1u<<27), "GIMPLE");
    const long here = ftell(asm_out_file);
    check(here >= 0, "seekable assembly required");
    ++index_;
    skip = replacement = false;
    if (!replay) {
        // GCC has no read-only API for next_decl_uid. Consume one slot on
        // both paths at each boundary and verify the resulting object.
        current = Frame{(unsigned int)size, max_label_num(), 0, index_, here, 0, allocate_decl_uid(), 0,
                        TREE_NOTHROW(current_function_decl), 0, 0, 0};
        return;
    }
    check(fread(&current, sizeof(current), 1, state) == 1 && current.index == index_
          && current.size && current.size < (1u<<27) && current.from >= 0
          && current.to > current.from, "state");
    check(current.first >= 0 && current.next >= current.first && current.next-current.first < (1<<20)
          && current.first_uid >= 0 && current.next_uid > current.first_uid
          && current.next_uid-current.first_uid < (1<<20), "bad counter");
    if (!consistent(current.first == max_label_num(), "initial label")
        || !consistent(current.first_uid == allocate_decl_uid(), "initial UID")
        || !consistent(current.entry_nothrow == TREE_NOTHROW(current_function_decl), "entry nothrow"))
        return;
    baseline.resize(current.size);
    check(fread(baseline.data(), 1, current.size, state) == current.size, "short state");
    if (size == current.size && !memcmp(data, baseline.data(), size)) {
        // Keep the complete prefix of the real output. After the edit we
        // accept no further changes and will never enter a second RTL pipeline.
        if (!changed) return;
        skip = skipped = true;
        // set_nothrow_function_flags propagates facts to callers. Without
        // replaying this effect we get different EH edges in later GIMPLE.
        if (!current.entry_nothrow && current.exit_nothrow) {
            cgraph_node *node = cgraph_node::get(current_function_decl);
            check(node && node->get_availability() >= AVAIL_AVAILABLE, "interposable");
            for (auto *edge = node->callers; edge; edge = edge->next_caller)
                edge->can_throw_external = false;
            node->set_nothrow_flag(true);
        }
        DECL_DEFER_OUTPUT(current_function_decl) = 0;
        TREE_ASM_WRITTEN(current_function_decl) = 1;
        while (max_label_num() < current.next) gen_label_rtx();
        for (int u = current.first_uid + 1; u < current.next_uid; ++u)
            check(allocate_decl_uid() == u, "UID sequence");
    } else {
        replacement = true;
        if (!consistent(++changed == 1, "more than one GIMPLE difference")) return;
        fprintf(events, "%u %ld %ld %ld ", index_, current.from, current.to, here);
    }
}

void end() {
    if (!replay) {
        current.next = max_label_num();
        current.next_uid = allocate_decl_uid();
        current.exit_nothrow = TREE_NOTHROW(current_function_decl);
        current.align_needed = crtl->stack_alignment_needed;
        current.preferred = crtl->preferred_stack_boundary;
        current.to = ftell(asm_out_file);
        check(current.to > current.from && fwrite(&current, sizeof(current), 1, state) == 1
              && fwrite(data, 1, size, state) == size, "write state");
    } else {
        if (!consistent(current.exit_nothrow == TREE_NOTHROW(current_function_decl), "exit nothrow")
            || !consistent(current.next_uid == allocate_decl_uid(), "new decls")
            || !consistent(current.next == max_label_num(), "new labels")
            || (!skip && !consistent(current.align_needed == crtl->stack_alignment_needed
                                     && current.preferred == crtl->preferred_stack_boundary, "stack alignment")))
            return;
    }
    if (replay && replacement) {
        fprintf(events, "%ld\n", ftell(asm_out_file));
    }
    free(data);
    data = nullptr;
    size = 0;
}

void gate(void *arg, void *) {
    if (ordinary) return;
    const char *pass = current_pass->name;
    if (!strcmp(pass, "expand")) {
        check(*static_cast<bool *>(arg) && !data && !optimize, "expand gate");
        begin();
        if (skip) *static_cast<bool *>(arg) = false;
    } else if (!strcmp(pass, "*rest_of_compilation")) {
        check(data && *static_cast<bool *>(arg), "RTL gate");
        if (skip) *static_cast<bool *>(arg) = false;
    } else if (!strcmp(pass, "*clean_state")) {
        check(data && *static_cast<bool *>(arg), "cleanup gate");
        end();
        // No RTL exists on a match. cgraph_node::release_body frees the GIMPLE CFG.
        if (skip) *static_cast<bool *>(arg) = false;
    }
}

void finish(void *, void *) {
    check(index_ && !data, "unfinished unit");
    if (replay && !ordinary) {
        check(fgetc(state) == EOF && !ferror(state) && changed == 1, "incomplete replay");
        // Poison the partial file. Only the harness may consume a checked
        // range of its bytes. Even an accidental g++ -c must fail here.
        check(fputs("\n\t.error \"incomplete igcc experiment output\"\n", asm_out_file) >= 0,
              "guard partial assembly");
    }
    if (!ordinary) fprintf(events, "done %u %u\n", index_, changed);
    check(!ferror(events) && !fclose(events) && !fclose(state), "closing files");
}
}

int plugin_init(plugin_name_args *info, plugin_gcc_version *v) {
    if (!plugin_default_version_check(v, &gcc_version) || info->argc != 2 ||
        !info->argv[0].value || !info->argv[1].value ||
        strcmp(info->argv[1].key, "events")) return 1;
    allow_continue = !strcmp(info->argv[0].key, "continue");
    replay = allow_continue || !strcmp(info->argv[0].key, "probe");
    if (!replay && strcmp(info->argv[0].key, "record")) return 1;
    state = fopen(info->argv[0].value, replay ? "rb" : "wbx");
    events = fopen(info->argv[1].value, "wx");
    if (!state || !events) return 1;
    register_callback(info->base_name, PLUGIN_OVERRIDE_GATE, gate, nullptr);
    register_callback(info->base_name, PLUGIN_FINISH_UNIT, finish, nullptr);
    return 0;
}
