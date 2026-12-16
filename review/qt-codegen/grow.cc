// Exercise GCC's dynamic object sizes at a PHI for two allocation sites.
// The buffer is always large enough, and offsets stay within the allocation.
using size_type = __SIZE_TYPE__;

extern "C" __attribute__((noinline))
size_type capacity_after(unsigned steps, size_type batch)
{
    if (steps > 32 || batch < 1 || batch > 1024)
        return 0;
    size_type length = 0;
    size_type capacity = 256;
    char *block = (char *)__builtin_malloc(capacity);
    if (!block)
        return 0;
    size_type total = 0;
    while (steps--) {
        if (capacity - length < batch) {
            capacity += batch * 2;
            char *larger = (char *)__builtin_realloc(block, capacity);
            if (!larger) {
                __builtin_free(block);
                return 0;
            }
            block = larger;
        }
        total += __builtin_dynamic_object_size(block + length, 0);
        length += batch;
    }
    __builtin_free(block);
    return total;
}

#ifdef TEST_MAIN
int main()
{
    for (unsigned n = 0; n <= 32; n++)
        for (size_type batch = 1; batch <= 1024; batch++) {
            size_type expected = 0;
            size_type room = 256;
            for (unsigned k = 0; k < n; k++) {
                if (room < batch)
                    room += batch * 2;
                expected += room;
                room -= batch;
            }
            if (capacity_after(n, batch) != expected)
                return 1;
        }
    return 0;
}
#endif
