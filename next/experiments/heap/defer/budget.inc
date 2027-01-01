// SPDX-License-Identifier: GPL-3.0-or-later
// Numeric inputs here are bytes unless explicitly labeled. This is a Linux trial.
static bool
igcc_unsigned_value (const char *s, unsigned long long *out)
{
  if (!*s)
    return false;
  unsigned long long n = 0;
  for (; *s; ++s)
    {
      unsigned digit = (unsigned char) *s - '0';
      if (digit > 9 || n > (~0ULL - digit) / 10)
        return false;
      n = n * 10 + digit;
    }
  *out = n;
  return true;
}

static bool
igcc_read_host_room (const char *file, unsigned long long *result)
{
  char text[4097];
  int fd = open (file, O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK);
  if (fd < 0)
    return false;
  ssize_t n = read (fd, text, sizeof (text) - 1);
  close (fd);
  if (n <= 0 || memchr (text, 0, n))
    return false;
  text[n] = 0;
  const char tag[] = "\nMemAvailable:";
  char *s = strstr (text, tag);
  if (!s || strstr (s + 1, tag))
    return false;
  s += sizeof (tag) - 1;
  while (*s == ' ' || *s == '\t')
    ++s;
  char *p = strchr (s, ' ');
  if (!p || strncmp (p, " kB\n", 4))
    return false;
  *p = 0;
  unsigned long long kib;
  if (!igcc_unsigned_value (s, &kib) || kib > ~0ULL / 1024)
    return false;
  *result = kib * 1024;
  return true;
}

// A finite limit at any level must leave room for the next interval.
// Include charged filesystem pages. Do not predict how much can be reclaimed.
static bool
igcc_charge (const char *root, const char *path, unsigned long long limit,
             unsigned long long *room)
{
  char name[1152], value[32];
  int n = snprintf (name, sizeof (name), "%s%s/memory.current", root, path);
  unsigned long long current;
  if (n < 0 || (size_t) n >= sizeof (name)
      || igcc_limit_line (name, value, sizeof (value)) != 1
      || !igcc_unsigned_value (value, &current) || current >= limit)
    return false;
  if (limit - current < *room)
    *room = limit - current;
  return true;
}

static bool
igcc_has_room (unsigned long long room, long logical)
{
  const unsigned long long mib = 1024 * 1024;
  return logical > 0 && logical <= 4096
    && room >= (1536 + 512 * (unsigned long long) logical) * mib;
}
