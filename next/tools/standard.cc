// SPDX-License-Identifier: GPL-3.0-or-later
#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cmath>
#include <complex>
#include <filesystem>
#include <iostream>
#include <map>
#include <memory>
#include <numeric>
#include <ranges>
#include <sstream>
#include <string>
#include <variant>
#include <vector>

template<class R>
auto histogram(const R& values) {
    std::map<int, std::vector<double>> bins;
    for (auto v : values)
        bins[std::lround(std::abs(v))].push_back(std::arg(v));
    std::vector<std::pair<int, double>> result;
    for (auto& [k, row] : bins)
        result.emplace_back(k, std::accumulate(row.begin(), row.end(), 0.0) / row.size());
    std::ranges::sort(result);
    return result;
}
int main() {
    std::vector<std::complex<float>> points;
    std::complex<float> z;
    while (std::cin >> z)
        points.push_back(z);
    for (const auto& [k, a] : histogram(points))
        std::cout << k << ' ' << a << '\n';
}
