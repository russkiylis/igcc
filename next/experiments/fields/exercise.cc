// SPDX-License-Identifier: GPL-3.0-or-later
// Model type identity, linked fields and one possible in-place invalidation.
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cstddef>
using namespace std;

enum kind { RECORD_TYPE, QUAL_UNION_TYPE, INTEGER_CST, FIELD_DECL, OTHER };
struct node {
    kind code;
    unsigned uid;
    bool odr = true;
    node *fields = nullptr, *size = nullptr, *bytes = nullptr, *offset = nullptr, *type = nullptr;
};
using tree = node *;
#define TREE_CODE(t) (t)->code
#define TREE_TYPE(t) (t)->type
#define TYPE_CXX_ODR_P(t) (t)->odr
#define TYPE_FIELDS(t) (t)->fields
#define TYPE_SIZE(t) (t)->size
#define TYPE_SIZE_UNIT(t) (t)->bytes
#define TYPE_UID(t) (t)->uid
#define DECL_FIELD_OFFSET(t) (t)->offset
#define DECL_SIZE(t) (t)->size
#define DECL_SIZE_UNIT(t) (t)->bytes

struct invalidated {};
#define abort() throw invalidated()
#include "index.inc"
#undef abort

static bool
test (node &t, node *fn=nullptr)
{
    igcc_class_lookup x;
    bool skip = x.lookup (&t, fn);
    if (!skip && igcc_fields_policy.slots) {
        x.visit (t.fields);
        x.finish ();
    }
    return x.hit;
}

int main ()
{
    node number {INTEGER_CST, 12}, kind {OTHER, 21}, other {RECORD_TYPE, 7};
    node a {FIELD_DECL, 15, false, nullptr, &number, &number, &number, &kind};
    node b {RECORD_TYPE, 7, true, &a, &number, &number};
    auto slots = igcc_fields_policy.slots;
    bool hit = slots != 0;
    assert (!test (b));
    assert (test (b) == hit);
    assert (!test (b, &other));
    other = b;
    assert (!test (other));          // same uid, new address
    ++b.uid;
    assert (!test (b));
    assert (test (other) == (slots > 1));
    node copy = a;
    other.fields = &copy;
    assert (!test (other));
    assert (test (other) == hit);
    other.size = &kind;
    assert (!test (other));
    other.size = &number;
    other.odr = false;
    assert (!test (other));
    other.odr = true;
    other.code = QUAL_UNION_TYPE;
    assert (!test (other));
    other.code = RECORD_TYPE;
    assert (test (other) == hit);
    // Mutating an offset while keeping all key fields is deliberately
    // invisible to the fast variant. The shadow traversal must reject it.
    copy.offset = &kind;
    bool mismatch = false;
    try {
        assert (test (other) == hit);
    } catch (const invalidated &) {
        mismatch = true;
    }
    assert (mismatch == igcc_fields_policy.verify);
    puts ("checked lookup and in-place mutation");
}
