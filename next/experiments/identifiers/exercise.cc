// SPDX-License-Identifier: GPL-3.0-or-later
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <climits>
struct cpp_hash_table { unsigned collisions; };
using hashnode = int *;
#include "recent.inc"

int main ()
{
  int a=10,b=20;
  cpp_hash_table pool{UINT_MAX-1}, secondary{}, other{};
  igcc_id_open (&secondary,6);
  igcc_id_open (&pool,14);
  igcc_id_open (&other,14);
  const unsigned char one[3]={'a',0,'z'}, two[3]={'a',0,'k'};
  auto test = [&](cpp_hash_table *t, const unsigned char *s, unsigned n, hashnode answer,
                  unsigned hops, bool hit=false)
  {
    unsigned start=t->collisions;
    igcc_id_probe probe(t,s,n,112);
    bool use=hit && igcc_id_mode.slots && !igcc_id_mode.verify;
    assert(probe.matched==(hit && igcc_id_mode.slots));
    hashnode found=probe.cached ();
    assert(bool(found)==use);
    if (!found)
      {
        t->collisions+=hops;
        if (answer)
          found=probe.found(answer);
        else
          probe.absent();
      }
    assert(answer==found && t->collisions-start==hops);
  };
  // Same hash and length with distinct binary spellings, including a zero.
  test(&pool,one,3,nullptr,0);
  test(&pool,one,3,&a,3);
  test(&pool,one,3,&a,3,true);
  test(&pool,two,3,&b,7);
  test(&pool,two,3,&b,7,true);
  test(&pool,two,1,&a,0);
  test(&secondary,two,1,&b,2);
  test(&other,two,1,&b,1);
  test(&pool,two,1,&a,0,true);
  test(&pool,two,0,nullptr,0);
  test(&pool,reinterpret_cast<const unsigned char *>("_____________"),13,&a,0);
  igcc_id_reset(&pool,false);
  test(&pool,two,1,&a,4);
  test(&pool,two,1,&a,4,true);
  igcc_id_reset(&pool,true);
  test(&pool,two,1,&b,0);
  igcc_id_open(&pool,14);
  test(&pool,two,1,&b,0);
  test(&pool,two,1,&b,0,true);
  igcc_id_reset(&pool,true);
}
