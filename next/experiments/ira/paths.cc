// SPDX-License-Identifier: GPL-3.0-or-later
// Exercise registers, memory, branches, subregs and tied operands in one small unit.
using word = unsigned;

__attribute__((noinline)) word straight(word x, word y) {
    return ((x + y) ^ x) - (y << 1);
}

template<unsigned K>
__attribute__((noinline)) word mix(word x, const word *data, unsigned n) {
    for (unsigned i = 0; i < n; ++i) {
        x ^= data[i] + (x >> 2);
        if (x & (1u << (K & 31)))
            x = straight(x, K + i);
        else
            x = x * (K | 1) + static_cast<unsigned short>(x);
#if defined(__GNUC__)
        __asm__ volatile ("" : "+r" (x) : "m" (data[i]));
#endif
    }
    return x;
}

template<unsigned K>
word descend(word x, const word *p) {
    if constexpr (K == 0)
        return x;
    else
        return descend<K-1>(mix<K>(x, p, 3), p);
}

int main(int argc, char **) {
    const word values[] = {7, 19, 51u * word(argc)};
    word x = descend<48>(argc, values);
    return int(x % 211);
}
