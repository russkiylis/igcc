// SPDX-License-Identifier: GPL-3.0-or-later
// Compile the actual gate and budget snippets against synthetic procfs and cgroup data.
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <unistd.h>
#include <sys/resource.h>

static int igcc_limit_line (const char *, char *, size_t);
#include "budget.inc"
#ifdef WITH_GCC
#include "generated.inc"
#else
static int
igcc_limit_line (const char *name, char *out, size_t capacity)
{
  FILE *f = fopen (name, "r");
  if (!f)
    return 0;
  size_t n = fread (out, 1, capacity, f);
  fclose (f);
  if (n < 2 || n >= capacity || out[n-1] != '\n')
    return -1;
  out[n-1] = 0;
  return 1;
}
#endif

static unsigned probes;
static bool room;
static bool igcc_probe_room ()
{
  ++probes;
  errno = EBUSY;
  return room;
}
#include "gate.inc"

static void check (bool ok)
{
  if (!ok) std::abort ();
}

static void write_data (const char *path, const char *s)
{
  FILE *f = fopen (path, "w");
  check (f && fputs (s, f) >= 0 && !fclose (f));
}

int main ()
{
  unsigned long long bytes;
  check (igcc_unsigned_value ("18446744073709551615", &bytes) && bytes == ~0ULL);
  check (!igcc_unsigned_value ("18446744073709551616", &bytes));
  check (!igcc_unsigned_value ("", &bytes) && !igcc_unsigned_value ("-2", &bytes));
  check (!igcc_unsigned_value ("20e2", &bytes));
  write_data ("mem", "MemTotal: 999999 kB\nMemAvailable:   17123 kB\n");
  check (igcc_read_host_room ("mem", &bytes) && bytes == 17123*1024);
  write_data ("mem", "MemTotal: 1 kB\nMemAvailable: 2 kB");
  check (!igcc_read_host_room ("mem", &bytes));
  write_data ("mem", "X\nMemAvailable: 1 kB\nMemAvailable: 2 kB\n");
  check (!igcc_read_host_room ("mem", &bytes));
  write_data ("mem", "X\nMemAvailable: 18014398509481984 kB\n");
  check (!igcc_read_host_room ("mem", &bytes));
  const size_t mib = 1024*1024;
  check (!igcc_has_room (7679ULL*mib, 12) && igcc_has_room (7680ULL*mib, 12));
  check (!igcc_has_room (~0ULL, 0) && !igcc_has_room (~0ULL, 4097));
  write_data ("memory.current", "1073741824\n");
  bytes = 10000ULL*mib;
  check (igcc_charge (".", "", 2048ULL*mib, &bytes) && bytes == 1024ULL*mib);
  check (igcc_charge (".", "", 4096ULL*mib, &bytes) && bytes == 1024ULL*mib);
  check (!igcc_charge (".", "", 1024ULL*mib, &bytes));
  write_data ("memory.current", "max\n");
  check (!igcc_charge (".", "", 1024ULL*mib, &bytes));
#ifdef WITH_GCC
  // Both the real exp2 helper and its derived counterpart must check parent limits.
  write_data ("memory.current", "8192\n");
  write_data ("memory.high", "9000\n");
  write_data ("memory.max", "10000\n");
  write_data ("leaf/memory.high", "max\n");
  write_data ("leaf/memory.max", "25000\n");
  write_data ("leaf/memory.current", "1024\n");
  write_data ("membership", "0::/leaf\n");
  double startup = 50000;
  check (igcc_memory_budget ("membership", ".", &startup) && startup == 9000);
  bytes = 50000;
  check (igcc_remaining ("membership", ".", &bytes) && bytes == 808);
  write_data ("leaf/memory.current", "24900\n");
  check (igcc_remaining ("membership", ".", &bytes) && bytes == 100);
  write_data ("membership", "0::/leaf/..\n");
  check (!igcc_remaining ("membership", ".", &bytes));
  write_data ("membership", "0::/leaf\n");
  check (!unlink ("leaf/memory.current") && !igcc_remaining ("membership", ".", &bytes));
  write_data ("leaf/memory.current", "10\n");
  check (!unlink ("memory.high") && !igcc_remaining ("membership", ".", &bytes));
#endif
  room = true;
  errno = EDQUOT;
  check (igcc_may_wait (512*mib,true) && probes == 1 && errno == EDQUOT);
  room = false;
  check (igcc_may_wait (639*mib,true) && probes == 1);
  check (!igcc_may_wait (640*mib,true) && probes == 2 && !igcc_next_probe);
  room = true;
  check (igcc_may_wait (640*mib,true) && probes == 3);
  check (!igcc_may_wait (641*mib,false) && probes == 3 && !igcc_next_probe);
  check (igcc_may_wait (3000*mib,true) && probes == 4);
  check (!igcc_may_wait (3072*mib,true) && probes == 4 && !igcc_next_probe);
}
