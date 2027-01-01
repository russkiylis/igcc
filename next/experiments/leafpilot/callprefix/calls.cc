// SPDX-License-Identifier: GPL-3.0-or-later
// Compile only. Some functions use an ABI different from the host ABI.
struct Pair { long first, second; };
typedef long (*Indirect) (long, long);

extern long combine (long, long);
extern int report (int, ...);
extern Pair pair_result (long, long);
extern long pure_call (long) __attribute__((pure));
extern long const_call (long) __attribute__((const));
extern int save_point (void *) __attribute__((returns_twice));
extern void fail () __attribute__((noreturn));
extern long windows_style (long, long) __attribute__((ms_abi));
extern long unix_style (long, long) __attribute__((sysv_abi));

long
mixed (long start, Indirect callback, volatile long *out)
{
  long value = combine (start, start + 1);
  Pair pair = pair_result (value, start);
  long crossed = callback (pair.first, pair.second);
  *out = pure_call (crossed) + const_call (pair.second);
  return combine (report (2, crossed, *out), *out);
}

long
conditional (int n, long x, void *state)
{
  if (save_point (state))
    return -1;
  for (int i = 0; i < n; ++i)
    {
      if (i & 1)
        x = windows_style (x, i);
      else
        x = unix_style (x, i);
      __asm__ volatile ("" : "+r" (x) : : "memory", "cc");
    }
  if (n < 0)
    fail ();
  return x;
}

long
tail (long x, long y)
{
  return combine (x, y);
}
