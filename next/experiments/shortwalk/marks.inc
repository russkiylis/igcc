// SPDX-License-Identifier: GPL-3.0-or-later
// One owner per walk. No process-wide tags, reusable trees or fake pset.
struct igcc_walk_marks
{
  using table = hash_set<tree>;
  static constexpr unsigned capacity = 16;
  static constexpr unsigned probes = 4;

  tree local[capacity];
  unsigned mask = 0;
  alignas(table) unsigned char storage[sizeof (table)];
  table *spilled = nullptr;

#ifdef IGCC_WALK_AUDIT
  table reference;
#endif
#ifdef IGCC_WALK_COUNTS
  unsigned kind = 1;
  unsigned long long calls = 0;
  unsigned long long duplicate = 0;
#endif

  igcc_walk_marks () = default;
  igcc_walk_marks (const igcc_walk_marks &) = delete;
  igcc_walk_marks &operator= (const igcc_walk_marks &) = delete;

  ~igcc_walk_marks ()
  {
#ifdef IGCC_WALK_COUNTS
    igcc_walk_observe (kind, calls, duplicate, spilled != nullptr,
                       sizeof (local), sizeof (storage));
#endif
    if (spilled)
      spilled->~table ();
  }

  bool promote (tree key)
  {
    // The first four occupied slots need not include every key. Move all
    // valid entries before querying GCC's ordinary visited set.
    spilled = new (storage) table (capacity * 2);
    for (unsigned i = 0; i < capacity; ++i)
      if ((mask >> i) & 1u)
        spilled->add (local[i]);
    return spilled->add (key);
  }

  bool insert (tree key)
  {
    if (spilled)
      return spilled->add (key);
    unsigned bits = (unsigned) ((uintptr_t) key >> 3);
    unsigned i = (bits ^ (bits >> 8)) & (capacity - 1);
    for (unsigned probe = 0; probe < probes; ++probe)
      {
        unsigned bit = 1u << i;
        if (!(mask & bit))
          {
            mask |= bit;
            local[i] = key;
            return false;
          }
        if (local[i] == key)
          return true;
        i = (i + 1) & (capacity - 1);
      }
    return promote (key);
  }

  bool add (tree key)
  {
    bool seen = insert (key);
#ifdef IGCC_WALK_AUDIT
    if (reference.add (key) != seen)
      abort ();
#endif
#ifdef IGCC_WALK_COUNTS
    ++calls;
    duplicate += seen;
#endif
    return seen;
  }
};
