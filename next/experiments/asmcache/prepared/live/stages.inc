// SPDX-License-Identifier: GPL-3.0-or-later
// Sample phase changes and count the genericization callbacks on either side.
// Clock reads at each genericization cost time. This variant is for profiling.
enum IgccStage {
    igcc_unit_start, igcc_eof_seen, igcc_templates_done, igcc_frontend_done,
    igcc_last_parse, igcc_last_deferred, igcc_parse_count, igcc_deferred_count,
    igcc_after_count, igcc_first_pass, igcc_ipa_start, igcc_ipa_end, igcc_all_start,
    igcc_gc_count, igcc_gc_front, igcc_gc_ipa, igcc_gc_after,
    igcc_loop_count, igcc_loop_first, igcc_loop_flags,
    igcc_value_count, igcc_value_first, igcc_value_flags, igcc_stage_count
};
static IgccNs igcc_stages[igcc_stage_count], igcc_collect_at;

static IgccNs igcc_sample() {
    IgccNs tick = igcc_clock() - igcc_started;
    check(at_eof >= 0 && at_eof <= 3, "unexpected C++ phase");
    if (at_eof && !igcc_stages[at_eof]) igcc_stages[at_eof] = tick;
    return tick;
}
static void igcc_unit(void *, void *) {
    if (!igcc_front) igcc_stages[igcc_unit_start] = igcc_sample();
}
static void igcc_ipa_begin(void *, void *) {
    check(!igcc_stages[igcc_ipa_start] && !igcc_front, "duplicate IPA");
    igcc_stages[igcc_ipa_start] = igcc_sample();
}
static void igcc_ipa_done(void *, void *) {
    check(igcc_stages[igcc_ipa_start] && !igcc_stages[igcc_ipa_end] && !igcc_front, "bad IPA");
    igcc_stages[igcc_ipa_end] = igcc_sample();
}
static void igcc_first_function(void *, void *) {
    if (!igcc_front && !igcc_stages[igcc_all_start])
        igcc_stages[igcc_all_start] = igcc_sample();
}
static void igcc_pass(void *, void *) {
    if (!igcc_front && (!igcc_stages[igcc_first_pass] ||
        (at_eof > 0 && at_eof <= 3 && !igcc_stages[at_eof]))) {
        const auto tick = igcc_sample();
        if (!igcc_stages[igcc_first_pass]) igcc_stages[igcc_first_pass] = tick;
    }
}
static void igcc_gc_begin(void *, void *) {
    if (igcc_front) return;
    check(!igcc_collect_at, "nested collection");
    igcc_collect_at = igcc_sample();
}
static void igcc_gc_done(void *, void *) {
    if (igcc_front) return;
    check(igcc_collect_at, "unfinished collection");
    const auto phase = igcc_stages[igcc_ipa_end] ? igcc_gc_after :
                       igcc_stages[igcc_ipa_start] ? igcc_gc_ipa : igcc_gc_front;
    igcc_stages[phase] += igcc_sample() - igcc_collect_at;
    ++igcc_stages[igcc_gc_count];
    igcc_collect_at = 0;
}
static void igcc_spot(tree fn, IgccNs tick, int slot) {
    ++igcc_stages[slot];
    if (!igcc_stages[slot+1]) igcc_stages[slot+1] = tick;
    unsigned bits = 0;
    if (DECL_DECLARED_CONSTEXPR_P(fn)) bits |= 1;
    if (DECL_IMMEDIATE_FUNCTION_P(fn)) bits |= 2;
    if (DECL_DISREGARD_INLINE_LIMITS(fn) ||
        lookup_attribute("always_inline", DECL_ATTRIBUTES(fn))) bits |= 4;
    if (DECL_DECLARED_INLINE_P(fn)) bits |= 8;
    if (DECL_LANG_SPECIFIC(fn) && DECL_TEMPLATE_INSTANTIATION(fn)) bits |= 16;
    if (DECL_ARTIFICIAL(fn)) bits |= 32;
    if (at_eof) bits |= 64;
    igcc_stages[slot+2] |= bits;
}
static void igcc_front_function(void *arg, void *) {
    if (igcc_front) return;
    const auto tick = igcc_sample();
    if (!at_eof) {
        igcc_stages[igcc_last_parse] = tick;
        ++igcc_stages[igcc_parse_count];
    } else if (at_eof == 1) {
        igcc_stages[igcc_last_deferred] = tick;
        ++igcc_stages[igcc_deferred_count];
    } else ++igcc_stages[igcc_after_count];
    tree fn = static_cast<tree>(arg);
    if (!fn || TREE_CODE(fn) != FUNCTION_DECL || !main_input_filename) return;
    auto a = expand_location(DECL_SOURCE_LOCATION(fn));
    if (!a.file || strcmp(a.file, main_input_filename) || a.line <= 0 || a.line > 512) return;
    auto b = expand_location(input_location);
    if (!b.file || strcmp(b.file, main_input_filename)) return;
    if (a.line <= 403 && b.line >= 403) igcc_spot(fn, tick, igcc_loop_count);
    if (a.line <= 512 && b.line >= 512) igcc_spot(fn, tick, igcc_value_count);
}
static void igcc_stages_register(const char *name) {
    register_callback(name, PLUGIN_START_UNIT, igcc_unit, nullptr);
    register_callback(name, PLUGIN_PRE_GENERICIZE, igcc_front_function, nullptr);
    register_callback(name, PLUGIN_PASS_EXECUTION, igcc_pass, nullptr);
    register_callback(name, PLUGIN_ALL_IPA_PASSES_START, igcc_ipa_begin, nullptr);
    register_callback(name, PLUGIN_ALL_IPA_PASSES_END, igcc_ipa_done, nullptr);
    register_callback(name, PLUGIN_ALL_PASSES_START, igcc_first_function, nullptr);
    register_callback(name, PLUGIN_GGC_START, igcc_gc_begin, nullptr);
    register_callback(name, PLUGIN_GGC_END, igcc_gc_done, nullptr);
}
static bool igcc_write_stages(FILE *out) {
    if (igcc_collect_at) return false;
    for (int i = 0; i < igcc_stage_count; ++i)
        if (fprintf(out, "%llu%c", igcc_stages[i], i+1 == igcc_stage_count ? '\n' : ' ') <= 0)
            return false;
    return true;
}
