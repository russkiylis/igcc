// SPDX-License-Identifier: GPL-3.0-or-later
// Force both direct TLS addressing and address materialization.
static __thread volatile int local_i __attribute__((tls_model("local-exec")));
static __thread volatile long long local_d __attribute__((tls_model("initial-exec")));
extern __thread volatile long dynamic_l;

__attribute__((noinline, noclone))
long long touch_tls (volatile long long *p, int x)
{
  local_i = x;
  local_d = p[1] + local_i;
  dynamic_l = local_i + p[2];
  p[0] = dynamic_l;
  return local_d;
}

__attribute__((noinline, noclone))
unsigned long long recover_moves (volatile unsigned long long *p, unsigned x)
{
  unsigned long long y = p[0];
  volatile unsigned long long tmp = y + (x | 1U);
  if (x & 1U)
    p[1] = tmp;
  else
    p[2] = y;
  return tmp;
}
