// SPDX-License-Identifier: GPL-3.0-or-later
// The equality scan already reaches the end. Retain the address of its link.
static void
merge_tlist (struct tlist **to, struct tlist *add, int copy)
{
  while (add)
    {
      tlist *next = add->next;
      tlist **link = to;
      bool found = false;
      while (tlist *item = *link)
        {
          if (candidate_equal_p (item->expr, add->expr))
            {
              found = true;
              if (!item->writer)
                item->writer = add->writer;
            }
          link = &item->next;
        }
      if (!found)
        {
          *link = copy ? new_tlist (nullptr, add->expr, add->writer) : add;
          (*link)->next = nullptr;
        }
      add = next;
    }
}
