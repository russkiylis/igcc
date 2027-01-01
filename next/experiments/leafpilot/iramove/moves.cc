// SPDX-License-Identifier: GPL-3.0-or-later
// Compile only. The selected x86 ISA need not be available on the host.
template<class T> __attribute__((noinline, noclone)) T
transfer (T value, volatile T *dest, const volatile T *source)
{
  T loaded = *source;
  *dest = value;
  volatile T copy = loaded;
  return copy;
}

unsigned char
byte_move (unsigned char x, unsigned char *p)
{
  return transfer<unsigned char> (x, p, p + 1);
}

short
halfword_move (short x, short *p)
{
  return transfer<short> (x, p, p + 1);
}

int
word_move (int x, int *p)
{
  return transfer<int> (x, p, p + 1);
}

unsigned long long
doubleword_move (unsigned long long x, unsigned long long *p)
{
  return transfer<unsigned long long> (x, p, p + 1);
}

__attribute__((target("sse2,no-mmx"), noinline)) long
per_function_sse (long x, volatile long *p)
{
  long y = p[2];
  p[3] = x;
  return y;
}

__attribute__((target("avx512f,avx512bw"), noinline)) long
per_function_avx512 (long x, volatile long *p)
{
  long y = p[2];
  p[3] = x;
  return y;
}

int
tied_operand (int x)
{
  int result;
  __asm__ volatile ("" : "=r" (result) : "0" (x));
  return result;
}

int
early_clobber (int x, int y)
{
  int result;
  __asm__ volatile ("" : "=&r" (result) : "r" (x), "rm" (y));
  return result;
}

unsigned long long
constants (unsigned long long x, volatile unsigned long long *p)
{
  p[0] = 0;
  p[1] = 0xffffffffffffffffULL;
  p[2] = x + 1;
  return (x << 23) | (x >> 41);
}
