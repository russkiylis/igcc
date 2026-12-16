// Compile next to gcc-eol.inc, extracted from gcc/input.cc by run.py.
// Model the byte search with growing windows, no I/O or pointer relocation.
#include <cstddef>
#include <cstdint>
#include <algorithm>
#include "gcc-eol.inc"

extern "C" uint64_t scan(char* p, size_t n, size_t cap, int resume) {
    uint64_t hash = 0;
    size_t start = 0, cursor = 0, end = std::min(n, cap);
    while (start < n) {
        char* result = find_end_of_line(p + cursor, end - cursor);
        if (result) {
            start = static_cast<size_t>(result - p) + 1;
            hash = hash * 65599 + start;
            cursor = start;
        } else if (end == n) {
            if (p[n-1] == '\r') hash = hash * 65599 + n;
            break;
        } else {
            cursor = resume && end > start ? end - 1 : start;
            end = std::min(n, end * 2);
        }
    }
    return hash;
}
