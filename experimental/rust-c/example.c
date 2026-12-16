// A complete translation unit in the experimental subset.
unsigned mix(unsigned x, unsigned k) {
    return ((x ^ (x >> 16)) * 0x7feb352dU + k) ^ (x << 7);
}

int between(int a, int b, int c) {
    return (a <= b) & (b <= c);
}
