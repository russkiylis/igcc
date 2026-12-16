// Compile as C++20.  The negative variants are separate diagnostic controls.
template<class, class> constexpr bool same = false;
template<class T> constexpr bool same<T, T> = true;

template<class T> struct box { using type = T; };
template<class T, class U = T> struct pair_of { using second = U; };
template<class T> using named = typename box<T>::type;

struct incomplete;
typedef int integer;
static_assert(same<pair_of<int>, pair_of<integer, int>>);
static_assert(same<pair_of<const int&>::second, const int&>);
static_assert(same<named<const incomplete*>, const incomplete*>);
static_assert(!same<pair_of<int, long>, pair_of<long, int>>);

template<class T> struct outer {
  using self = outer<T>;
  template<class U> struct inner { using type = pair_of<T, U>; };
};
template<class T, class U> using member = typename outer<T>::template inner<U>::type;
static_assert(same<member<int, double>, pair_of<int, double>>);
static_assert(same<outer<double>::self, outer<double>>);

template<template<class> class W, class T> using rebind = W<T>;
template<class... Ts> struct list {};
template<class... Ts> using mapped = list<rebind<box, Ts>...>;
static_assert(same<mapped<>, list<>>);
static_assert(same<mapped<int, const int&>, list<box<int>, box<const int&>>>);

template<class T> concept has_type = requires { typename T::type; };
template<has_type T> struct checked { using type = typename T::type; };
template<class T> concept accepts = requires { typename checked<T>::type; };
static_assert(accepts<box<int>> && !accepts<double>);
template<class T, int N = sizeof(T)> struct sized { static constexpr int size = N; };
static_assert(sized<char>::size == 1);
static_assert(sizeof(box<pair_of<int>>) > 0);

extern "C" int probe(int x) { return x + sized<pair_of<int, double>>::size; }

#if defined(IGCC_ATTRIBUTE)
typedef int aligned_integer __attribute__((aligned(16)));
using attribute_case = box<aligned_integer>;
#endif

#if IGCC_NEGATIVE == 1
using wrong_kind = pair_of<42, int>;
#elif IGCC_NEGATIVE == 2
template<class T> using pointer = T*;
template<class... Ts> using bad_expansion = pointer<Ts...>;
#elif IGCC_NEGATIVE == 3
using bad_constraint = checked<int>;
#endif
