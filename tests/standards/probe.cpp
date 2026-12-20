// SPDX-License-Identifier: GPL-3.0-or-later
// Build this unmodified file with each ISO and GNU spelling accepted by G++.
#include <algorithm>
#include <cstdio>
#include <string>
#include <vector>
#include "interface.hpp"

template<class T> struct Box {
    T x;
    explicit Box(T v) : x(v) {}
    T get() const { return x; }
};

#if __cplusplus >= 201103L
template<class... Args> struct Arity {
    static constexpr int value = sizeof...(Args);
};
static_assert(Arity<int, double>::value == 2, "parameter pack");
#endif
#if __cplusplus >= 201402L
constexpr int sum(int n) {
    int t = 0;
    for (int i = 1; i <= n; ++i) t += i;
    return t;
}
static_assert(sum(3) == 6, "constexpr loop");
#endif
#if __cplusplus >= 201703L
template<class... T> constexpr int fold(T... v) {
    if constexpr (sizeof...(v)) return (v + ...);
    else return 0;
}
static_assert(fold(1, 2, 3) == 6);
#endif
#if __cplusplus >= 202002L
#include <concepts>
#include <source_location>
template<class T> concept Addable = requires (T a) { { a + a } -> std::same_as<T>; };
consteval int twice(Addable auto n) { return n + n; }
static_assert(twice(3) == 6 && std::source_location::current().column() != 0);
#endif
#if __cplusplus > 202002L
constexpr int constant_context() {
    if consteval { return 1; } else { return 0; }
}
static_assert(constant_context() == 1);
#endif
#if __cplusplus > 202302L
struct Message {
    constexpr const char *data() const { return "ok"; }
    constexpr std::size_t size() const { return 2; }
};
static_assert(true, Message{});
#endif

int main() {
    const int data[] = {6, 3, 1};
    std::vector<int> values(data, data + 3);
    std::sort(values.begin(), values.end());
    const std::string text = greeting(std::string("gcc"));
    Box<int> answer(values.back() * 7);
#ifdef __STRICT_ANSI__
    const int strict = 1;
#else
    typeof(answer.get()) copied = answer.get();
    const int strict = ({ copied == 42 ? 0 : -1; });
#endif
    std::printf("%ld %d %d %s\n", static_cast<long>(__cplusplus), strict,
                answer.get(), text.c_str());
    return text == "igcc" && answer.get() == 42 ? 0 : 1;
}
