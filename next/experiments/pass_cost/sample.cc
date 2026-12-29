// SPDX-License-Identifier: GPL-3.0-or-later
// Low-overhead CPU sampling in a single, private cc1plus process.
// Optional research plugin. No attachment to another process. No files or service.
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <csignal>
#include <link.h>
#include <pthread.h>
#include <sys/time.h>
#include <ucontext.h>
#include <unistd.h>
#include "gcc-plugin.h"
#include "plugin-version.h"

int plugin_is_GPL_compatible;

namespace {
using Word = std::uint32_t;
using Address = std::uintptr_t;
using Cell = std::atomic<Word>;
static_assert(Cell::is_always_lock_free && std::atomic<Address>::is_always_lock_free);
constexpr Word capacity = 131072;
constexpr Word late = Word(1) << 31;
constexpr Word shared = 0;
Cell count, phase;
Cell records[capacity];
std::atomic<Address> low, high, base;
unsigned child;
unsigned interval;

int executable(dl_phdr_info *info, size_t, void *) {
    if (info->dlpi_name && info->dlpi_name[0]) return 0;
    Address begin = UINTPTR_MAX, end = 0;
    for (unsigned i = 0; i < info->dlpi_phnum; ++i) {
        const ElfW(Phdr) &p = info->dlpi_phdr[i];
        if (p.p_type != PT_LOAD || !(p.p_flags & PF_X)) continue;
        if (begin > p.p_vaddr) begin = p.p_vaddr;
        if (end < p.p_vaddr + p.p_memsz) end = p.p_vaddr + p.p_memsz;
    }
    if (end <= begin || end >= late) return -1;
    base = info->dlpi_addr;
    low = info->dlpi_addr + begin;
    high = info->dlpi_addr + end;
    return 1;
}

// Only lock-free stores and loads here. One thread, SIGPROF automatically
// blocked during the handler. No stack walking, memory allocation or I/O.
void tick(int, siginfo_t *, void *opaque) {
    auto *state = static_cast<const ucontext_t *>(opaque);
#if defined(__linux__) && defined(__x86_64__)
    const Address pc = state->uc_mcontext.gregs[REG_RIP];
#elif defined(__linux__) && defined(__aarch64__)
    const Address pc = state->uc_mcontext.pc;
#else
#error "This optional GCC profiling plugin needs a supported Linux signal context"
#endif
    const Word i = count.load(std::memory_order_relaxed);
    if (i >= capacity) return;
    const Word offset = (pc >= low.load(std::memory_order_relaxed)
                         && pc < high.load(std::memory_order_relaxed))
                        ? Word(pc - base.load(std::memory_order_relaxed)) : shared;
    records[i].store(offset | phase.load(std::memory_order_relaxed), std::memory_order_relaxed);
    count.store(i+1, std::memory_order_relaxed);
}

void begin_sampling() {
    count = 0;
    phase = 0;
    itimerval timer{};
    timer.it_interval.tv_usec = interval;
    timer.it_value = timer.it_interval;
    if (setitimer(ITIMER_PROF, &timer, nullptr)) _exit(125);
}
void begin(void *, void *) { begin_sampling(); }
void after_fork() {
    child = 1;
    begin_sampling();
}
void enter_ipa(void *, void *) { phase = late; }

void finish(void *, void *) {
    itimerval timer{};
    if (setitimer(ITIMER_PROF, &timer, nullptr)) _exit(125);
    const Word n = count.load();
    if (!n || n >= capacity) _exit(125);
    // Only the private harness receives these relative offsets. It resolves
    // them with nm, then keeps symbol counts and discards the offsets.
    std::fprintf(stderr,"igcc-sample %u %u %u",child,interval,n);
    for (Word i=0; i<n; ++i) std::fprintf(stderr," %x",records[i].load());
    fputc('\n',stderr);
}
}

int plugin_init(plugin_name_args *info, plugin_gcc_version *version) {
    if (!plugin_default_version_check(version,&gcc_version)) return 1;
    if (dl_iterate_phdr(executable, nullptr) != 1) return 1;
    itimerval old{};
    struct sigaction previous{}, action{};
    if (getitimer(ITIMER_PROF,&old)
        || old.it_value.tv_sec || old.it_value.tv_usec
        || sigaction(SIGPROF,nullptr,&previous)
        || previous.sa_handler != SIG_DFL) return 1;
    sigemptyset(&action.sa_mask);
    action.sa_flags = SA_SIGINFO | SA_RESTART;
    action.sa_sigaction = tick;
    interval = 1001u + (unsigned(getpid()) % 443u);
    if (sigaction(SIGPROF,&action,nullptr) || pthread_atfork(nullptr,nullptr,after_fork)) return 1;
    const char *name = info->base_name;
    register_callback(name,PLUGIN_START_UNIT,begin,nullptr);
    register_callback(name,PLUGIN_ALL_IPA_PASSES_START,enter_ipa,nullptr);
    register_callback(name,PLUGIN_FINISH_UNIT,finish,nullptr);
    return 0;
}
