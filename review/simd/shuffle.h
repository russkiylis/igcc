// This header belongs only to the optional Linux/x86-64 comparison executable.
// A low nibble identifies a possible match. Map every other input to a byte
// whose low nibble differs from that index. Bytes >= 128 force a zero lookup
// which cannot match the original high byte. NUL itself maps to 1.
#if defined(__linux__) && defined(__x86_64__) && defined(IGCC_LINE_DISPATCH)
template<bool hand>
static const uchar *
__attribute__ ((__target__ ("avx2"), __noinline__))
line_shuffle (const uchar *s, const uchar *end)
{
  typedef char v32 __attribute__ ((__vector_size__ (32)));
  const v32 map = {1, 0, 0, 0, 0, 0, 0, 0, 0, 0, '\n', 0, '\\', '\r', 0, '?',
                   1, 0, 0, 0, 0, 0, 0, 0, 0, 0, '\n', 0, '\\', '\r', 0, '?'};
  while (end - s >= 32)
    {
      v32 v, selected;
      __builtin_memcpy (&v, s, sizeof (v));
      unsigned int mask;
      if (hand)
        __asm__ ("vpshufb {%[bytes], %[map], %[tmp]|%[tmp], %[map], %[bytes]}\n\t"
                 "vpcmpeqb {%[bytes], %[tmp], %[tmp]|%[tmp], %[tmp], %[bytes]}\n\t"
                 "vpmovmskb {%[tmp], %[mask]|%[mask], %[tmp]}"
                 : [tmp] "=&x" (selected), [mask] "=r" (mask)
                 : [bytes] "x" (v), [map] "x" (map));
      else
        {
          selected = __builtin_ia32_pshufb256 (map, v);
          mask = __builtin_ia32_pmovmskb256 ((v32) (selected == v));
        }
      if (mask)
        return s + __builtin_ctz (mask);
      s += 32;
    }
  return igcc_line_sse2 (s, end);
}
#endif
