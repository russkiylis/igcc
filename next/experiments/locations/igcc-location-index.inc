/* SPDX-License-Identifier: GPL-3.0-or-later
   Non-serialized index for GCC 16's 64-bit ad-hoc locations.
   Each word combines a one-based array index with a hash fingerprint.
   Array relocation never changes a bucket.  Compare the whole key on a
   fingerprint match, including the discriminator and optional pointer.  */

struct igcc_location_index
{
  using word = uint64_t;
  static_assert (sizeof (location_t) == sizeof (word), "GCC 16 locations");

  word capacity = 256;
  unsigned shift = 56;
  word *slots;

  explicit igcc_location_index (word count = 0)
  {
    while (count >= capacity - capacity / 4)
      {
        capacity *= 2;
        --shift;
      }
    slots = XCNEWVEC (word, capacity);
  }

  igcc_location_index (const igcc_location_index &) = delete;
  igcc_location_index &operator= (const igcc_location_index &) = delete;

  ~igcc_location_index ()
  {
    free (slots);
  }

  static word hash (const location_adhoc_data &key)
  {
    word h = key.locus + key.src_range.m_start + key.src_range.m_finish
             + (uintptr_t) key.data + key.discriminator;
    h ^= h >> 32;
    h *= 0x9e3779b97f4a7c15ULL;
    return h ^ (h >> 29);
  }

  void grow (const location_adhoc_data *data)
  {
    word *old = slots;
    const word n = capacity;
    capacity *= 2;
    --shift;
    slots = XCNEWVEC (word, capacity);
    const word mask = capacity - 1;
    for (word i = 0; i < n; ++i)
      if (word entry = old[i])
        {
          word pos = entry & (n - 1);
          /* The old low bits hold POS.  When a table ever needs more
             home bits than the remaining hash bits, recompute the hash.
             No limit of 2^32 entries or 32-bit truncation of locations.  */
          word h = shift >= 32 ? entry : hash (data[pos - 1]);
          word j = h >> shift;
          while (slots[j])
            j = (j + 1) & mask;
          slots[j] = (h & ~mask) | pos;
        }
    free (old);
  }

  /* Return a zero-based position.  COUNT is also the index assigned
     on insertion.  The caller appends KEY to DATA in this case.  */
  word intern (const location_adhoc_data *data,
               const location_adhoc_data &key, word count)
  {
    if (count >= capacity - capacity / 4)
      grow (data);
    const word mask = capacity - 1;
    word h = hash (key);
    word fingerprint = h & ~mask;
    word i = h >> shift;
    while (word entry = slots[i])
      {
        word pos = (entry & mask) - 1;
        if ((entry & ~mask) == fingerprint
            && location_adhoc_data_eq (data + pos, &key))
          return pos;
        i = (i + 1) & mask;
      }
    slots[i] = fingerprint | (count + 1);
    return count;
  }
};
