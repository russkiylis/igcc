// SPDX-License-Identifier: GPL-3.0-or-later
// Cost model for our GCC 16.2 compiler process only. No pass changes.
// A forked lab2 child starts its own clock without charging the parent's wait.
#include <cstdio>
#include <cstdlib>
#include <ctime>
#include <pthread.h>
#include <unistd.h>
#include "gcc-plugin.h"
#include "plugin-version.h"
#include "tree.h"
#include "tree-pass.h"

int plugin_is_GPL_compatible;

namespace {
using Tick = unsigned long long;

Tick now() {
    timespec ts{};
    if (clock_gettime(CLOCK_MONOTONIC, &ts)) gcc_unreachable();
    return Tick(ts.tv_sec) * 1000000000u + ts.tv_nsec;
}

enum Stage { first, interprocedural, between, function, stage_count };
const char *labels[] = {"first", "ipa", "other", "function"};
struct Bucket {
    const opt_pass *pass;
    Tick ns;
    unsigned count;
    const char *name;
    int kind;
};
constexpr unsigned slots = 4096;
Bucket bins[slots]{};
Bucket stages[stage_count]{};
Stage stage, previous;
Tick started, last, phase, ggc, ggc_started, function_begin, minimum, maximum;
unsigned current, collections, forks;
bool in_collection;

void start() {
    started = phase = last = now();
    stage = first;
    stages[first].count = 1;
}

void child() {
    // A new child can only be measured before interprocedural passes.
    // No I/O, dynamic allocation or locking in the atfork callback.
    if (stage != first || in_collection || current || forks) _exit(125);
    forks = 1;
    collections = 0;
    ggc = 0;
    start();
}

void finish_interval(Tick t) {
    if (current)
        bins[current].ns += t - last;
    last = t;
    current = 0;
}

void enter(Stage next, Tick t) {
    finish_interval(t);
    stages[stage].ns += t - phase;
    phase = t;
    stage = next;
    ++stages[stage].count;
}

void ipa_start(void *, void *) {
    if (stage != first) gcc_unreachable();
    enter(interprocedural, now());
}

void ipa_end(void *, void *) {
    if (stage != interprocedural) gcc_unreachable();
    enter(between, now());
}

void function_start(void *, void *) {
    if (stage == function) gcc_unreachable();
    previous = stage;
    function_begin = now();
    enter(function, function_begin);
}

void function_end(void *, void *) {
    if (stage != function) gcc_unreachable();
    Tick t = now();
    const Tick cost = t - function_begin;
    if (!minimum || cost < minimum) minimum = cost;
    if (cost > maximum) maximum = cost;
    enter(previous, t);
}

void execute(void *data, void *) {
    if (stage != function) return;
    finish_interval(now());
    const auto *pass = static_cast<opt_pass *>(data);
    // Internal '*' passes do not all have a positive static pass number.
    unsigned id = 1 + (reinterpret_cast<size_t>(pass) >> 5) % (slots-1);
    for (unsigned count=0; bins[id].pass && bins[id].pass != pass; ++count) {
        if (count >= slots) gcc_unreachable();
        if (++id == slots) id = 1;
    }
    if (!pass->name) gcc_unreachable();
    auto &b = bins[id];
    if (!b.count) {
        b.pass = pass;
        b.name = pass->name;
        b.kind = pass->type;
    }
    ++b.count;
    current = id;
}

void gc_start(void *, void *) {
    if (in_collection) gcc_unreachable();
    in_collection = true;
    ggc_started = now();
}
void gc_end(void *, void *) {
    if (!in_collection) gcc_unreachable();
    in_collection = false;
    ggc += now() - ggc_started;
    ++collections;
}

void begin(void *, void *) { start(); }

void finish(void *, void *) {
    if (stage == function || in_collection || !started) gcc_unreachable();
    Tick t = now();
    finish_interval(t);
    stages[stage].ns += t - phase;
    std::fprintf(stderr,"igcc-observe clock %u %llu %u %llu %llu %llu\n",
                 forks, t-started, collections, ggc, minimum, maximum);
    for (unsigned i=0; i<stage_count; ++i)
        std::fprintf(stderr,"igcc-observe stage %s %u %llu\n",
                     labels[i], stages[i].count, stages[i].ns);
    for (unsigned i=1; i<slots; ++i)
        if (bins[i].count)
            std::fprintf(stderr,"igcc-observe pass %d %d %u %llu %s\n",
                         bins[i].pass->static_pass_number, bins[i].kind, bins[i].count, bins[i].ns, bins[i].name);
}
}

int plugin_init(plugin_name_args *info, plugin_gcc_version *version) {
    if (!plugin_default_version_check(version, &gcc_version) || pthread_atfork(nullptr, nullptr, child))
        return 1;
    const char *name = info->base_name;
    register_callback(name, PLUGIN_START_UNIT, begin, nullptr);
    register_callback(name, PLUGIN_ALL_IPA_PASSES_START, ipa_start, nullptr);
    register_callback(name, PLUGIN_ALL_IPA_PASSES_END, ipa_end, nullptr);
    register_callback(name, PLUGIN_ALL_PASSES_START, function_start, nullptr);
    register_callback(name, PLUGIN_ALL_PASSES_END, function_end, nullptr);
    register_callback(name, PLUGIN_PASS_EXECUTION, execute, nullptr);
    register_callback(name, PLUGIN_GGC_START, gc_start, nullptr);
    register_callback(name, PLUGIN_GGC_END, gc_end, nullptr);
    register_callback(name, PLUGIN_FINISH_UNIT, finish, nullptr);
    return 0;
}
