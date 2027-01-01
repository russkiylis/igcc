// SPDX-License-Identifier: GPL-3.0-or-later
// Standalone compile-only probes for GCC's C++ traversal and parameter packs.
#if WALK_CASE == 0
template<class T> struct Node { T value; Node *next; };
template<class T> T read (Node<T> &n) { return n.next ? n.next->value : n.value; }
template int read (Node<int> &);

#elif WALK_CASE == 1
template<int I> struct Part {
  int value;
  explicit Part (int n = I) : value (n) {}
};
template<class... T> struct Inherit : T... {
  explicit Inherit (T... values) : T (values)... {}
  template<int I> int get () const { return Part<I>::value; }
};
template<class... T> int build (T... values) {
  Inherit<T...> result (values...);
  return result.template get<2> ();
}
int probe () { return build (Part<1>{}, Part<2>{}, Part<3>{}); }

#elif WALK_CASE == 2
template<class... T> struct Outer {
  template<T... values> struct Inner {
    static constexpr int size = sizeof... (values);
  };
};
static_assert (Outer<int, char>::Inner<3, 'a'>::size == 2, "typed");
static_assert (Outer<>::Inner<>::size == 0, "empty");

#elif WALK_CASE == 3
template<class... T> int count (T...) { return sizeof... (T); }
template<class... T> int nested (T... values) {
  int list[] = { 0, (count (values...) + int (values))... };
  return list[sizeof... (T)];
}
int probe () { return nested (1, 2L, 3U) + nested (); }

#elif WALK_CASE == 4
template<class...> struct List {};
template<class... T> using Row = List<List<T, T *>...>;
template<class... T> struct Derive : Row<T...> {
  using Base = Row<T...>;
  Base &get () { return *this; }
};
template struct Derive<int, int, char, long>;
template struct Derive<>;

#elif WALK_CASE == 5
template<class... T> struct Invalid { using type = T; };

#elif WALK_CASE == 6
template<class T> struct Invalid : T { Invalid () : T ()... {} };

#elif WALK_CASE == 7
template<class... T> struct Columns {
  template<class... U> int zip (U... values) {
    int data[] = { int (T (values))... };
    return data[0];
  }
};
int probe () { return Columns<int, int>{}.zip (1); }

#elif WALK_CASE == 8
template<class... T> int sum (T... args) {
  auto f = [args...] { return (0 + ... + args); };
  return f ();
}
int probe () { return sum (1, 2, 3, 4) + sum (); }

#elif WALK_CASE == 9
template<class... T> requires ((sizeof (T) > 1) && ...)
constexpr int value (T... x) {
  auto f = [...args = x] { return (0 + ... + args); };
  return f ();
}
static_assert (value (1, 2, 3) == 6);
static_assert (value () == 0);

#elif WALK_CASE == 10
template<class... T> constexpr int second (T... values) {
  return values...[1];
}
static_assert (second (3, 7, 9) == 7);

#elif WALK_CASE == 11
template<class... T> int invalid (T... xs) {
  return [xs] { return xs; } ();
}

#elif WALK_CASE == 12
template<int I> struct Item { int payload = I; virtual ~Item () = default; };
template<class... T> struct Composite : private virtual T... {
  Composite () : T{}... {}
  virtual ~Composite () = default;
};
template struct Composite<Item<1>, Item<2>, Item<3>>;

#elif WALK_CASE == 13
template<class T> struct Identity { using type = T; };
template<class...> struct Tuple {};
template<template<class> class... F> struct Meta {
  template<class T> using Result = Tuple<typename F<T>::type...>;
};
using Actual = Meta<Identity, Identity, Identity>::Result<unsigned>;
Actual probe () { return {}; }

#elif WALK_CASE == 14
template<class... T> int expand (T... values) {
  int data[] = { 0, int (values)... };
  return data[sizeof... (T)];
}
#include "large.inc"
#else
#error No WALK_CASE selected
#endif
