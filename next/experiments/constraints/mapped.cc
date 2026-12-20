// SPDX-License-Identifier: GPL-3.0-or-later
// Compile-time stress case. Each tag is a distinct template argument.
#include <concepts>
#include <utility>
#include <initializer_list>

template<int I> struct Tag {
    static constexpr int id = I;
    constexpr int value() const { return id; }
};
template<class T> concept HasId = requires { T::id; };
template<class Unused, class T> concept Second =
    requires(const T& t) { { t.value() } -> std::same_as<int>; };
template<class T, class U> concept Different =
    HasId<T> && HasId<U> && (T::id != U::id);
template<class Outer> struct Pair {
    template<class Inner> requires Different<Outer, Inner>
    static constexpr bool accepts() { return true; }
};

template<class T> requires HasId<T> && Second<void, T>
constexpr int extract(T t) { return t.value(); }
constexpr int extract(...) { return -1; }

template<int I> consteval bool check() {
    static_assert(Pair<Tag<I>>::template accepts<Tag<I + 1>>());
    static_assert(!Different<Tag<I>, Tag<I>>);
    return extract(Tag<I>{}) == I;
}
template<int... I> consteval bool all(std::integer_sequence<int, I...>) {
    for (bool item : {check<I>()...})
        if (!item) return false;
    return true;
}
static_assert(!Second<void, int>);
static_assert(extract(7) == -1);
static_assert(all(std::make_integer_sequence<int, 900>{}));
int call(Tag<12> t) { return extract(t); }
