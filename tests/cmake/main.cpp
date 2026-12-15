#include <numeric>
#include <vector>
int answer(int);
int main() {
    const std::vector<int> data{4, 5, 4};
    return answer(std::accumulate(data.begin(), data.end(), 0)) != 42;
}
