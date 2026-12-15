// Small program for the compile-and-link benchmark.
#include "eigen.cpp"
#include <cmath>

int main() {
    Matrix x(2, 3);
    x << 1, 2, 3,
         6, 4, 2;
    const Matrix cov = covariance(x);
    return std::abs(cov(0, 0) - 2.0 / 3) > 1e-12 ||
           std::abs(cov(0, 1) + 4.0 / 3) > 1e-12 ||
           std::abs(cov(1, 1) - 8.0 / 3) > 1e-12;
}
