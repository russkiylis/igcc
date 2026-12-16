// Focused cc1plus input. No headers, precompiled headers, cached objects or runtime libraries.
template<class... T> struct sequence {};
template<class T> struct box { using type = T; };
template<class T> using alias = typename box<T>::type;
template<class T, class U> constexpr bool same = false;
template<class T> constexpr bool same<T,T> = true;
template<class... Ts> using paired = sequence<sequence<Ts, alias<Ts>>...>;
static_assert(same<paired<>, sequence<>>);
static_assert(same<paired<char, int>, sequence<sequence<char,char>, sequence<int,int>>>);

template<class... Ts>
concept summers = requires(Ts... t) { (0 + ... + t); };
static_assert(summers<> && summers<int, char> && !summers<box<int>>);

template<class... Ts> requires summers<Ts...>
constexpr auto sum(Ts... t) noexcept(noexcept((0 + ... + t))) -> decltype((0 + ... + t)) {
    auto inner = [...xs=t] {
        return [=]<class... Us>(Us... ys) {
            if constexpr (sizeof...(Us) == sizeof...(Ts))
                return (0 + ... + (xs + ys));
            else
                return 0;
        };
    };
    return inner()(t...);
}
static_assert(sum() == 0 && sum(1,2,3) == 12 && noexcept(sum(1, 2)));
template<int I> struct base {
    constexpr explicit base(int v) : value{v} {}
    int value;
};
template<int... I> struct derived : base<I>... {
    constexpr explicit derived(int x) : base<I>(x + I)... {}
    constexpr int total() const { return (0 + ... + base<I>::value); }
};
static_assert(derived<1,4>{2}.total() == 9);

template<class X, class Y = X, class Z = Y> struct triple {
    Z z;
    triple(X x) : z{x} {}
};
template<class X, class Y = X> using via_alias = triple<X, Y>;
#ifdef __GNUC__
# ifndef __clang__
via_alias deduced{3};
static_assert(same<decltype(deduced), triple<int>>);
# endif
#endif
struct [[gnu::abi_tag("walk")]] tagged {};
using pointer = tagged*;
template<class T> struct result { T data; };
template<class... Ts> result<pointer> tags(Ts...) { return {}; }
extern "C" int walk_probe(int x) {
    auto p = tags(x,x,alias<int>{});
    return sum(x,3) + (p.data != nullptr);
}

#if WALK_BAD == 1
template<class... T> void bad(T... t) { (void)t; }
#elif WALK_BAD == 2
template<class... T> struct bad { using type = sequence<T, alias<T>>; };
#elif WALK_BAD == 3
template<class... T> int bad(T... t) {
    return [...x=t] { return x; }();
}
#elif WALK_BAD == 4
template<class... T> void bad() noexcept(sizeof(T) != 1);
#endif

int main() { return walk_probe(5) == 16 ? 0 : 1; }
