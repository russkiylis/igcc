// Link the actual patched functions, not a second copy of the algorithm.
#define IGCC_SCANNER_LIBRARY
#include "scan.cc"

int main ()
{
  _cpp_init_lexer ();
  const bool avx = __builtin_cpu_supports ("avx2");
  if (avx != (search_line_fast == igcc_line_avx2)) return 5;
  if (guard (avx)) return 2;
  alignas (64) uchar bytes[128];
  unsigned checked = 0;
  // Cross two vector widths and every byte alignment. Also test a CR
  // sentinel. The historical G++ fallback expects padding around input.
  for (unsigned start = 0; start != 32; ++start)
    for (unsigned value = 0; value != 256; ++value)
      for (unsigned offset = 0; offset != 64; ++offset)
        {
          memset (bytes, 'x', sizeof (bytes));
          uchar *s = bytes + start;
          s[offset] = value;
          s[64] = (start & 1) ? '\r' : '\n';
          bool match = value == '\r' || value == '\n' || value == '\\' || value == '?';
          const uchar *expected = s + (match ? offset : 64);
          if (igcc_line_sse2 (s, s+64) != expected
              || (avx && igcc_line_avx2 (s, s+64) != expected)
              || search_line_fast (s, s+64) != expected)
            return 3;
          ++checked;
        }
  printf ("dispatch %s, exhaustive %u\n", kind (search_line_fast), checked);
}
