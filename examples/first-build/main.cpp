#include <iostream>

extern "C" int answer(void);

int main() {
    const int n = answer();
    std::cout << "Hello from C and C++: " << n << '\n';
    return n == 42 ? 0 : 1;
}
