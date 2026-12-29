// SPDX-License-Identifier: GPL-3.0-or-later
// One single-threaded experimental C++ parser. If the old guard is
// looked up while reading the common subtree, do not switch headers.
static hashnode igcc_guard_watched;
static bool igcc_guard_seen;

void
igcc_guard_observe (hashnode watched)
{
  igcc_guard_seen = false;
  igcc_guard_watched = watched;
}

bool
igcc_guard_unchanged (hashnode expected)
{
  return igcc_guard_watched == expected && !igcc_guard_seen;
}

static inline hashnode
igcc_guard_return (hashnode node)
{
  if (node == igcc_guard_watched)
    igcc_guard_seen = true;
  return node;
}
