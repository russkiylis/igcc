/* SPDX-License-Identifier: GPL-3.0-or-later
   Match the three exact substrings tested by direct.inspect.  Binary input,
   including NUL, is deliberate. The caller limits each regular file to 64 MiB. */
#include <stddef.h>
#include <string.h>

int
unsupported (const char *s, size_t n)
{
  const char *end = s + n;
  const char *p = s;
  while ((p = memchr (p, '.', (size_t) (end - p))) != NULL)
    {
      if ((end - p >= 7 && memcmp (p, ".incbin", 7) == 0)
          || (end - p >= 9 && memcmp (p, ".include ", 9) == 0))
        return 1;
      ++p;
    }
  p = s;
  while ((p = memchr (p, 'G', (size_t) (end - p))) != NULL)
    {
      if (p - s >= 7 && end - p >= 14
          && memcmp (p - 7, "pragma GCC dependency", 21) == 0)
        return 1;
      ++p;
    }
  return 0;
}
