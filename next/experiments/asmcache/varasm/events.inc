// SPDX-License-Identifier: GPL-3.0-or-later
// Included only in the private research build. No GCC pointer is retained.
namespace igcc_va {
static_assert (sizeof (unsigned) == 4, "32-bit unsigned required");
static const unsigned limit = 262144;
static int fd = -1;
static unsigned buffer[512][6];
static unsigned used, count, labels, full, check = 2166136261u;

static void
put (const void *p, size_t left)
{
  const char *data = static_cast<const char *> (p);
  while (left)
    {
      ssize_t n = write (fd, data, left);
      if (n < 0 && errno == EINTR)
        continue;
      if (n <= 0)
        _exit (125);
      data += n;
      left -= n;
    }
}

static void
finish ()
{
  int saved = errno;
  const unsigned end[6] = {0x444e4556u, count, labels, check, full, 0};
  put (buffer, used * sizeof (buffer[0]));
  put (end, sizeof (end));
  if (close (fd))
    _exit (125);
  fd = -1;
  errno = saved;
}

static void
start ()
{
  int saved = errno;
  const char *path = getenv ("IGCC_VARASM_LOG");
  if (path)
    {
      if (*path != '/' || fd >= 0)
        _exit (125);
      fd = open (path, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0600);
      if (fd < 0 || atexit (finish))
        _exit (125);
      const unsigned head[6] = {0x31524156u, 1, sizeof (buffer[0]), limit, 0, 0};
      put (head, sizeof (head));
    }
  errno = saved;
}

static void
event (unsigned tag, tree decl, unsigned key, unsigned detail)
{
  if (count == limit)
    {
      full = 1;
      return;
    }
  int saved = errno;
  unsigned *row = buffer[used++];
  row[0] = tag;
  row[1] = cfun ? (unsigned) current_function_funcdef_no : ~0u;
  row[2] = current_function_decl ? (unsigned) DECL_UID (current_function_decl) : ~0u;
  row[3] = decl && DECL_P (decl) ? (unsigned) DECL_UID (decl) : ~0u;
  row[4] = key;
  row[5] = detail;
  for (int i = 0; i != 6; ++i)
    check = (check ^ row[i]) * 16777619u;
  ++count;
  if (tag >= 1 && tag <= 4)
    ++labels;
  if (used == 512)
    {
      put (buffer, sizeof (buffer));
      used = 0;
    }
  errno = saved;
}
}
#define IGCC_VA(TAG, DECL, KEY, DETAIL) \
  do { if (igcc_va::fd >= 0) igcc_va::event (TAG, DECL, KEY, DETAIL); } while (0)
