// SPDX-License-Identifier: GPL-3.0-or-later
// Check the exact table implementation on relocated data and colliding keys.
#include <cassert>
#include <cstdint>
#include <cstdlib>
#include <cstdio>
#include <vector>

using location_t = std::uint64_t;
struct location_adhoc_data {
    location_t locus;
    struct { location_t m_start, m_finish; } src_range;
    void *data;
    unsigned discriminator;
};
static bool location_adhoc_data_eq(const location_adhoc_data *a, const location_adhoc_data *b) {
    return a->locus == b->locus && a->src_range.m_start == b->src_range.m_start
        && a->src_range.m_finish == b->src_range.m_finish && a->data == b->data
        && a->discriminator == b->discriminator;
}

#define XCNEWVEC(T, N) static_cast<T*>(std::calloc(N, sizeof(T)))
#include "igcc-location-index.inc"

int main() {
    constexpr location_t high = (location_t{1} << 62) - 1;
    constexpr location_t count = 131105;
    std::vector<location_adhoc_data> data;
    igcc_location_index idx;
    char payload[8];
    for (location_t n = 0; n < count; ++n) {
        location_t locus = (n << 32) | 67;
        location_adhoc_data key = {locus, {high - n, high - n + 1}, &payload[n % 8], unsigned(n % 7)};
        if (n < 300) {
            // The full hashes all agree. Key equality must break ties.
            key = {n, {high - n, high}, nullptr, 1};
        }
        assert(idx.intern(data.data(), key, data.size()) == n);
        data.push_back(key);
        if (!(n & 2047)) std::vector<location_adhoc_data>(data).swap(data);
        assert(idx.intern(data.data(), key, data.size()) == n);
    }
    igcc_location_index restored(count);
    for (location_t n = 0; n < count; ++n)
        assert(restored.intern(data.data(), data[n], n) == n);
    for (location_t n = count; n; --n) {
        assert(idx.intern(data.data(), data[n-1], count) == n-1);
        assert(restored.intern(data.data(), data[n-1], count) == n-1);
    }
    std::printf("%zu original and reconstructed positions OK\n", data.size());
}
