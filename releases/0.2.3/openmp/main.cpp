#include <array>
#include <cstdio>
#include <numeric>
#include <omp.h>

extern "C" int transform(int *, int);

#pragma omp declare target
int offset = 11;
#pragma omp end declare target

int main()
{
    constexpr int n = 512;
    std::array<int, n> values{};
    std::iota(values.begin(), values.end(), 1);
    if (!transform(values.data(), n))
        return 1;
    int sum = 0;
    int threads = 0;
    #pragma omp parallel reduction(+:sum)
    {
        #pragma omp single
        threads = omp_get_num_threads();
        #pragma omp for
        for (int i = 0; i < n; ++i)
            sum += values[i];
    }
    #pragma omp target map(tofrom:sum)
    sum += offset;
    std::printf("threads=%d sum=%d\n", threads, sum);
    return threads != 2 || sum != n * (n + 1) / 2 * 7 + 11;
}
