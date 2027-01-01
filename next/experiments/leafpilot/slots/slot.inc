/* SPDX-License-Identifier: GPL-3.0-or-later
   Serve a single slot without changing the page list.  The sentinel
   following the last slot makes a one-past-end hint a normal miss.
   Leave misses, page management and finalizers to the original code.  */
static inline __attribute__ ((always_inline)) void *
igcc_try_alloc (size_t size, void (*f)(void *))
{
#if !GATHER_STATISTICS && GGC_DEBUG_LEVEL < 3 \
    && !defined (ENABLE_GC_CHECKING) && !defined (ENABLE_GC_ALWAYS_COLLECT) \
    && !defined (ENABLE_VALGRIND_CHECKING) && !defined (ENABLE_VALGRIND_ANNOTATIONS)
  if (size < NUM_SIZE_LOOKUP && !f)
    {
      const unsigned order = size_lookup[size];
      page_entry *entry = G.pages[order];
      if (entry && entry->num_free_objects > 1)
        {
          const unsigned hint = entry->next_bit_hint;
          const unsigned word = hint / HOST_BITS_PER_LONG;
          const unsigned long mask = 1UL << (hint % HOST_BITS_PER_LONG);
          if (!(entry->in_use_p[word] & mask))
            {
              const size_t amount = OBJECT_SIZE (order);
              entry->in_use_p[word] |= mask;
              entry->next_bit_hint = hint + 1;
              --entry->num_free_objects;
              G.allocated += amount;
              timevar_ggc_mem_total += amount;
              return entry->page + hint * amount;
            }
        }
    }
#else
  (void) size;
  (void) f;
#endif
  return NULL;
}
