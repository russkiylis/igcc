// Include the real file to call its private scanners. Only used by check_patch.py.
#include "lex.cc"

int main ()
{
  alignas (4096) static uchar bytes[8192];
  static const uchar Noise[] = {0, 'a', 0x7f, 0x80, 0xff};
  static const uchar Target[] = {'\n', '\r', '\\', '?'};
  unsigned checked = 0;
  _cpp_init_lexer ();
  for (unsigned offset = 4096 - 32; offset < 4096 + 16; ++offset)
    for (unsigned length = 0; length <= 64; ++length)
      for (uchar noise : Noise)
        for (uchar target : Target)
          {
            uchar *s = bytes + offset;
            // Force every over-read of the prefix to see a false match.
            memset (s - 16, '?', 16);
            memset (s, noise, length);
            s[length] = target;
            s[length + 1] = '\n';
            memset (s + length + 2, 0, 15);
            const uchar *end = s + length + 1;
            if (search_line_acc_char (s, end) != s + length
                || search_line_fast (s, end) != s + length)
              {
                fprintf (stderr, "offset=%u length=%u noise=%u target=%u\n",
                         offset, length, unsigned (noise), unsigned (target));
                return 1;
              }
            ++checked;
          }
  printf ("%u\n", checked);
}
