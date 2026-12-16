// Same invocation, data and clock for all three AVX2 kernels.
#define IGCC_SCANNER_LIBRARY
#include "scan.cc"
#include "shuffle.h"

static const scanner all_scans[] = { igcc_line_avx2, line_shuffle<false>, line_shuffle<true> };
static int
checks ()
{
  for (scanner f : all_scans)
    if (guard (true, f) != 0) return 1;
  uchar probe[96];
  unsigned exhaustive = 0;
  for (unsigned v = 0; v < 256; ++v)
    for (unsigned i = 0; i < 64; ++i)
      {
        memset (probe, 'a', sizeof (probe));
        probe[i] = v;
        probe[64] = '\n';
        bool mark = v == '?' || v == '\\' || v == '\r' || v == '\n';
        for (scanner f : all_scans)
          if (f (probe, probe + 64) != probe + (mark ? i : 64)) return 2;
        ++exhaustive;
      }
  printf ("exhaustive %u\n", exhaustive);
  return 0;
}

int main (int argc, char **argv)
{
  _cpp_init_lexer ();
  if (!__builtin_cpu_supports ("avx2") || search_line_fast != igcc_line_avx2)
    {
      printf ("SKIP no AVX2, active %s\n", kind (search_line_fast));
      return 77;
    }
  if (argc == 1) return checks ();
  if (argc != 3) return 3;
  FILE *f = fopen (argv[1], "rb");
  if (!f || fseek (f, 0, SEEK_END)) return 4;
  long bytes = ftell (f);
  if (bytes < 1 || bytes > (1 << 27)) return 5;
  rewind (f);
  uchar *base = new uchar[bytes + 1];
  if (fread (base, 1, bytes, f) != (size_t)bytes || fclose (f))
    return 6;
  base[bytes] = '\n';
  const int reps = atoi (argv[2]);
  if (reps <= 0 || reps > (1 << 20)) return 7;
  auto expected = run (search_line_fast, base, base + bytes, 1) * reps;
  for (int i = -1; i < 18; ++i)
    for (int j = 0; j < 3; ++j)
      {
        int idx = i < 0 ? j : ((i & 1 ? 2 - j : j) + i / 2) % 3;
        auto start = clock_ns ();
        auto checksum = run (all_scans[idx], base, base + bytes, reps);
        auto elapsed = clock_ns () - start;
        if (checksum != expected) return 8;
        if (i >= 0)
          printf ("%d %d %llu %llu\n", i, idx, elapsed, checksum);
      }
  delete[] base;
  return 0;
}
