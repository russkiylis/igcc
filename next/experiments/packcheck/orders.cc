// SPDX-License-Identifier: GPL-3.0-or-later
// Every order of blocks of sizes 1, 2, 3, 4 up to and including length 4.
// Compute the oracle using only integers, without any requires-expressions.
#include "nested.C"

template<unsigned N> struct Block { char data[N]; };

template<class... T>
concept AllWide = (requires(T v) { requires sizeof(v) > 1; } && ...);

template<class... T>
concept HasByte = (requires(T v) { requires sizeof(v) == 1; } || ...);

template<class... T>
concept AllMatchLength =
    (requires(T v) { requires sizeof(v) == sizeof...(T); } && ...);

template<class... T>
constexpr unsigned choose(T...) { return 0; }

template<class... T> requires AllWide<T...>
constexpr unsigned choose(T...) { return 1; }

template<unsigned... N>
consteval unsigned check() {
    constexpr bool wide = ((N > 1) && ...);
    constexpr bool byte = ((N == 1) || ...);
    constexpr bool match = ((N == sizeof...(N)) && ...);
    static_assert(AllWide<Block<N>...> == wide);
    static_assert(HasByte<Block<N>...> == byte);
    static_assert(AllMatchLength<Block<N>...> == match);
    static_assert(choose(Block<N>{}...) == unsigned(wide));
    if constexpr (sizeof...(N) < 4)
        return 1 + check<N..., 1>() + check<N..., 2>()
                 + check<N..., 3>() + check<N..., 4>();
    return 1;
}

static_assert(check<>() == 341);

int main() {
    if (f() != 6 || sum(5, 4L) != 9)
        return 1;
    if (choose(1, 2L) != 1 || choose(1, 'x') != 0 || choose('x', 2) != 0)
        return 2;
    return 0;
}
