// SPDX-License-Identifier: GPL-3.0-or-later
// Compact library example exercising constraints in standard algorithms and views.
#include <algorithm>
#include <concepts>
#include <ranges>
#include <iterator>
#include <span>
#include <string>
#include <vector>

struct Reading {
    std::string name;
    int level;
    bool active;
};
template<std::ranges::input_range Range, class Predicate>
    requires std::indirect_unary_predicate<Predicate, std::ranges::iterator_t<Range>>
std::vector<std::string> selected(Range&& range, Predicate accept) {
    auto names = range | std::views::filter(accept) | std::views::transform(&Reading::name);
    std::vector<std::string> result;
    std::ranges::copy(names, std::back_inserter(result));
    return result;
}
std::vector<std::string> recent(std::span<Reading> readings, int minimum) {
    std::ranges::sort(readings, std::ranges::greater{}, &Reading::level);
    return selected(readings | std::views::take(100), [minimum](const Reading& r) {
        return r.active && r.level >= minimum;
    });
}
