// SPDX-License-Identifier: GPL-3.0-or-later
// Linux libcpp's open_file skips a readable directory and keeps searching.
// A skipped *header* is different from -I and from a PCH directory. It must
// stay readable, keep its identity and pass the regular timestamp checks.
static bool
igcc_still_directory (const char *path, const struct stat &expected)
{
#if defined (__linux__) && defined (O_DIRECTORY) && defined (O_CLOEXEC)
  int fd = open (path, O_RDONLY | O_DIRECTORY | O_NOCTTY | O_CLOEXEC);
  if (fd < 0)
    return false;
  struct stat opened;
  bool same = (fstat (fd, &opened) == 0 && S_ISDIR (opened.st_mode)
               && opened.st_dev == expected.st_dev
               && opened.st_ino == expected.st_ino);
  return close (fd) == 0 && same;
#else
  return false;
#endif
}
