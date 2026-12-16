// SPDX-License-Identifier: GPL-3.0-or-later
// Lab-only sampler for a single threaded cc1plus, loaded explicitly with
// -fplugin. No perf permission, process inspection, or on-disk traces.
#include <signal.h>
#include <time.h>
#include <ucontext.h>
#include "gcc-plugin.h"
#include "plugin-version.h"

int plugin_is_GPL_compatible;
namespace {
constexpr unsigned capacity = 65536;
static volatile sig_atomic_t count;
static volatile sig_atomic_t pc[capacity];
static timer_t timer;
static timespec cpu_start;

void sample (int, siginfo_t *, void *context)
{
  // The lab cc1plus is a non-PIE ET_EXEC. Keep only low executable
  // addresses. Code in shared libraries goes into the unknown bucket.
  const ucontext_t *u = static_cast<ucontext_t *> (context);
#if defined (__linux__) && defined (__x86_64__)
  uintptr_t address = u->uc_mcontext.gregs[REG_RIP];
#elif defined (__linux__) && defined (__aarch64__)
  uintptr_t address = u->uc_mcontext.pc;
#else
#error "No native program counter for this host"
#endif
  unsigned n = count;
  if (n < capacity)
    {
      pc[n] = address < 0x80000000UL ? (sig_atomic_t) address : 0;
      count = n + 1;
    }
}

void finish (void *, void *)
{
  timer_delete (timer);
  timespec end;
  clock_gettime (CLOCK_PROCESS_CPUTIME_ID, &end);
  long long ns = 1000000000LL * (end.tv_sec - cpu_start.tv_sec) + end.tv_nsec - cpu_start.tv_nsec;
  const int n = count;
  fprintf (stderr, "igcc-self %lld %d\n", ns, n);
  for (int i = 0; i < n; ++i)
    fprintf (stderr, "%x\n", (unsigned) pc[i]);
}
}

int plugin_init (plugin_name_args *info, plugin_gcc_version *version)
{
  if (!plugin_default_version_check (version, &gcc_version))
    return 1;
  struct sigaction old = {}, act = {};
  if (sigaction (SIGPROF, nullptr, &old) || old.sa_handler != SIG_DFL)
    return 1;
  act.sa_flags = SA_SIGINFO | SA_RESTART;
  act.sa_sigaction = sample;
  sigemptyset (&act.sa_mask);
  sigevent ev = {};
  ev.sigev_notify = SIGEV_SIGNAL;
  ev.sigev_signo = SIGPROF;
  itimerspec interval = {{0, 1000000}, {0, 1000000}};
  if (sigaction (SIGPROF, &act, nullptr)
      || timer_create (CLOCK_PROCESS_CPUTIME_ID, &ev, &timer)
      || clock_gettime (CLOCK_PROCESS_CPUTIME_ID, &cpu_start)
      || timer_settime (timer, 0, &interval, nullptr))
    return 1;
  register_callback (info->base_name, PLUGIN_FINISH, finish, nullptr);
  return 0;
}
