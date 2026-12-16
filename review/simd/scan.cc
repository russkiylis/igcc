// This is a private test executable, compiled against the patched GCC libcpp.
// It never runs an unsupported function to find out what the processor has.
#include <initializer_list>
#include <sys/mman.h>
#include <time.h>
#define PACKAGE_SUFFIX "-14"
#include "lex.cc"
// system.h normally redirects this to libiberty. This client is standalone.
#undef fopen

#ifndef IGCC_LINE_DISPATCH
# error "Apply dispatch.patch to the GCC 14 libcpp source on Linux x86-64"
#endif

using scanner = const uchar * (*) (const uchar *, const uchar *);

static const char *
kind (scanner f)
{
  if (f == search_line_acc_char) return "word";
  if (f == igcc_line_avx2) return "avx2";
  if (f == igcc_line_sse2) return "sse2";
  return "legacy";
}

static int
guard (bool avx, scanner other = nullptr)
{
  const long page = sysconf (_SC_PAGESIZE);
  if (page < 1024 || page > (1 << 22)) return 2;
  auto p = (uchar *) mmap (nullptr, 3 * page, PROT_NONE,
                           MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
  if (p == MAP_FAILED || mprotect (p + page, page, PROT_READ | PROT_WRITE))
    return 2;
  static const uchar tokens[] = { '\n', '\r', '?', '\\' };
  static const uchar blanks[] = { ' ', 0, 0x7f, 0x80, 0xff };
  unsigned tests = 0;
  // The byte at end is the only sentinel. A vector must never cross the
  // protected page. Exercise start and end alignments independently.
  for (unsigned tail = 0; tail < 33; ++tail)
    for (unsigned length = 0; length <= 160; ++length)
      for (uchar v : blanks)
        for (uchar mark : tokens)
          for (unsigned extra : {0u, 1u, 16u, 31u, 32u, 65u})
            {
              if (!extra && mark != '\n' && mark != '\r') continue;
              uchar *end = p + 2 * page - 1 - tail;
              uchar *s = end - extra - length;
              memset (s - 32, '?', 32);
              memset (s, v, length + extra);
              *end = '\n';
              s[length] = mark;
              if (igcc_line_sse2 (s, end) != s + length
                  || (avx && igcc_line_avx2 (s, end) != s + length)
                  || (other && other (s, end) != s + length)
                  || search_line_fast (s, end) != s + length)
                {
                  fprintf (stderr, "mismatch tail=%u len=%u extra=%u v=%u mark=%u\n",
                           tail, length, extra, unsigned (v), unsigned (mark));
                  return 1;
                }
              ++tests;
            }
  if (munmap (p, 3 * page)) return 2;
  printf ("guard %u\n", tests);
  return 0;
}

static unsigned long long
clock_ns ()
{
  struct timespec now;
  if (clock_gettime (CLOCK_MONOTONIC, &now) != 0) exit (4);
  return 1000000000ull * now.tv_sec + now.tv_nsec;
}

static unsigned long long __attribute__ ((noinline))
run (scanner fn, const uchar *base, const uchar *end, int reps)
{
  unsigned long long total = 0;
  for (int i = 0; i < reps; ++i)
    {
      const uchar *s = base;
      for (;;)
        {
          const uchar *hit = fn (s, end);
          total += (hit - base) * 257ull + 1;
          if (hit == end) break;
          s = hit + 1;
        }
    }
  return total;
}

#ifndef IGCC_SCANNER_LIBRARY
int main (int argc, char **argv)
{
  _cpp_init_lexer ();
  const bool avx = __builtin_cpu_supports ("avx2");
  if (avx != (search_line_fast == igcc_line_avx2))
    return 5;
  printf ("dispatch %s cpu_avx2 %d\n", kind (search_line_fast), int (avx));
  if (argc == 1) return guard (avx);
  if (argc != 3) return 2;
  FILE *f = fopen (argv[1], "rb");
  if (!f || fseek (f, 0, SEEK_END)) return 2;
  long bytes = ftell (f);
  if (bytes < 1 || bytes > (1 << 27)) return 2;
  rewind (f);
  // Allow for the historical scanner's aligned word access at the end.
  auto base = new uchar[bytes + 64]();
  if (!base || fread (base, 1, bytes, f) != (size_t) bytes || fclose (f))
    return 2;
  base[bytes] = '\n';
  const int reps = atoi (argv[2]);
  if (reps <= 0 || reps > (1 << 20)) return 2;
  const scanner variants[] = { search_line_acc_char, igcc_line_sse2, search_line_fast };
  const auto expected = run (variants[0], base, base + bytes, 1) * reps;
  for (int i = -1; i < 12; ++i)
    for (int j = 0; j < 3; ++j)
      {
        // Alternate the two directions of all three cyclic permutations.
        int idx = i < 0 ? j : ((i & 1 ? 2 - j : j) + i / 2) % 3;
        auto start = clock_ns ();
        auto check = run (variants[idx], base, base + bytes, reps);
        auto elapsed = clock_ns () - start;
        if (check != expected) return 3;
        if (i >= 0)
          printf ("%d %d %s %llu %llu\n", i, idx, kind (variants[idx]), elapsed, check);
      }
  delete[] base;
  return 0;
}
#endif
