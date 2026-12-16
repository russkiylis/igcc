#include <omp.h>

#pragma omp declare target
int multiplier = 7;
#pragma omp end declare target

int transform(int *values, int n)
{
    int host = 0;
    #pragma omp target map(tofrom:values[0:n]) map(from:host)
    {
        host = omp_is_initial_device();
        for (int i = 0; i < n; ++i)
            values[i] *= multiplier;
    }
    return host;
}
