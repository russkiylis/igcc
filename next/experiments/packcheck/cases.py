# SPDX-License-Identifier: GPL-3.0-or-later
"""Nested requirements in a fold. Syntax-only inputs with no external headers."""
from pathlib import Path

HERE = Path(__file__).resolve().parent
DIALECTS = tuple(f"-std={gnu}++{v}" for v in (20,23,26) for gnu in ("c","gnu"))
CASES = {
    "original": (True, (HERE/"nested.C").read_text()),
    "minimal": (True, """
template<class... Ts>
concept C = (requires(Ts x) { requires sizeof(x) > 1; } && ...);
static_assert(C<int>);
"""),
    "mixed": (True, """
template<class... Ts>
concept C = (requires(Ts x) { requires sizeof(x) > 1; } && ...);
static_assert(C<>);
static_assert(C<int, long, int>);
static_assert(!C<char>);
static_assert(!C<int, char>);
static_assert(!C<char, int>);
static_assert(!C<long, long, char>);
static_assert(C<int, int>);
"""),
    "any": (True, """
template<class... Ts>
concept C = (requires(Ts x) { requires sizeof(x) == 1; } || ...);
static_assert(!C<>);
static_assert(!C<int, long, int>);
static_assert(C<char>);
static_assert(C<int, char>);
static_assert(C<char, int>);
static_assert(C<long, long, char>);
static_assert(!C<int, int>);
"""),
    "length": (True, """
template<unsigned N> struct A { char bytes[N]; };
template<class... Ts>
concept C = (requires(Ts x) { requires sizeof(x) == sizeof...(Ts); } && ...);
static_assert(C<A<1>>);
static_assert(!C<A<1>, A<1>>);
static_assert(C<A<2>, A<2>>);
static_assert(!C<A<2>, A<3>>);
static_assert(!C<A<2>>);
static_assert(C<A<3>, A<3>, A<3>>);
"""),
    "named": (True, """
template<class T> concept Scalar = requires(T x) { x+1; requires sizeof(x)>1; };
template<class... Ts> concept C = (Scalar<Ts> && ...);
static_assert(C<long, int> && !C<long, char>);
"""),
    "nested_concept": (True, """
template<class T> concept Wide = sizeof(T)>1;
template<class... Ts>
concept C = (requires(Ts x) { requires Wide<decltype(x)>; } && ...);
static_assert(C<int, long> && !C<int, char> && !C<char, long>);
"""),
    "non_type": (True, """
template<int N> struct A { char bytes[N]; };
template<int... I>
concept C = (requires(A<I> x) { requires sizeof(x)>1; } && ...);
static_assert(C<2,3> && !C<2,1> && !C<1,3>);
"""),
    "members": (True, """
template<class U> struct A {
  template<class... T> requires (requires(T x) { requires sizeof(x)>sizeof(U); } && ...)
  static constexpr bool f(T...) { return true; }
  static constexpr bool f(...) { return false; }
};
static_assert(A<char>::f(0, 1L));
static_assert(!A<char>::f(0, 'a'));
static_assert(!A<long>::f(1L));
"""),
    "dependent": (True, """
struct A { static constexpr bool ok = true; };
struct B { static constexpr bool ok = false; };
struct D {};
template<class... Ts> concept C =
  (requires(Ts v) { requires decltype(v)::ok; } && ...);
static_assert(C<A, A> && !C<A, B> && !C<A, D> && !C<D, A>);
"""),
    "combined": (True, """
template<class... T> concept C =
  (requires(T v) { requires sizeof(v) == 1 || sizeof(v)>2; } && ...);
struct Two { char bytes[2]; };
static_assert(C<char, int> && !C<char, Two> && !C<Two, int>);
"""),
    "simple": (True, """
struct X {};
template<class... T> concept C = (requires(T v) { v+1; } && ...);
static_assert(C<int, long> && !C<int, X>);
"""),
    "reject_last": (False, """
template<class... Ts>
concept C = (requires(Ts x) { requires sizeof(x)>1; } && ...);
template<class... T> requires C<T...> long f(T...);
long x = f(42, 'x');
"""),
    "reject_first": (False, """
template<class... Ts>
concept C = (requires(Ts x) { requires sizeof(x)>1; } && ...);
template<class... T> requires C<T...> long f(T...);
long x = f('x', 42);
"""),
    "reject_assert": (False, """
template<class... Ts>
concept C = (requires(Ts x) { requires sizeof(x)>1; } && ...);
static_assert(C<long, char, int>);
"""),
}
