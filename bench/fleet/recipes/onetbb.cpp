#include <oneapi/tbb/global_control.h>
#include <oneapi/tbb/parallel_for.h>
#include <oneapi/tbb/scalable_allocator.h>
#include <oneapi/tbb/version.h>

#include <cstddef>
#include <cstdint>
#include <iostream>
#include <vector>

int main() {
    namespace tbb = oneapi::tbb;
    if (TBB_runtime_interface_version() != TBB_INTERFACE_VERSION) return 1;

    tbb::global_control limit(tbb::global_control::max_allowed_parallelism, 4);
    constexpr std::size_t count = 4096;
    std::vector<std::uint32_t, tbb::scalable_allocator<std::uint32_t>> values(count);
    tbb::parallel_for(std::size_t{0}, count, [&](std::size_t i) {
        values[i] = (i + 1) * (i + 1);
    });
    std::uint64_t sum = 0;
    for (std::size_t i = 0; i != count; ++i) {
        if (values[i] != (i + 1) * (i + 1)) return 2;
        sum += values[i];
    }
    std::cout << "oneTBB parallel squares " << sum << '\n';
}
