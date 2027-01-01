// SPDX-License-Identifier: GPL-3.0-or-later
// Called only above the normal GCC threshold. Do not raise a finite process limit.
bool
igcc_probe_room ()
{
#if defined (HAVE_GETRLIMIT) && defined (RLIMIT_AS) && defined (RLIMIT_DATA) && defined (RLIMIT_RSS)
  struct rlimit value;
  if (getrlimit (RLIMIT_AS, &value) || value.rlim_cur != RLIM_INFINITY
      || getrlimit (RLIMIT_DATA, &value) || value.rlim_cur != RLIM_INFINITY
      || getrlimit (RLIMIT_RSS, &value) || value.rlim_cur != RLIM_INFINITY)
    return false;
  unsigned long long room;
  return igcc_read_host_room ("/proc/meminfo", &room)
    && igcc_remaining ("/proc/self/cgroup", "/sys/fs/cgroup", &room)
    && igcc_has_room (room, sysconf (_SC_NPROCESSORS_ONLN));
#else
  return false;
#endif
}
