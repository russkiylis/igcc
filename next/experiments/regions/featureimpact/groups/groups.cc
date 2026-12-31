// SPDX-License-Identifier: GPL-3.0-or-later
// Reuse the frozen validator verbatim, including the precise digest format.
// The harness is separate from the original one-request binary.
#define main igcc_original_input_main
#include "../../featureindex/inputs.cc"
#undef main

#include <sstream>
#include <string>
#include <unordered_set>

namespace {
constexpr std::size_t maximum = 16u << 20;
constexpr std::size_t max_groups = 32768;
constexpr std::size_t max_names = 262144;
constexpr char magic[] = "igcc-input-groups-1";

Bytes take(Bytes &from, std::size_t n) {
    require(n <= from.size());
    const Bytes part = from.substr(0, n);
    from.remove_prefix(n);
    return part;
}

std::uint32_t integer(Bytes &from) {
    std::uint32_t n = 0;
    for (unsigned char c : take(from, 4))
        n = (n << 8) | c;
    return n;
}

Bytes field(Bytes &from) {
    const auto n = from.find('\0');
    require(n != Bytes::npos && n && n < PATH_MAX);
    const Bytes name = take(from, n);
    from.remove_prefix(1);
    return name;
}

std::string binary(const Digest &id) {
    return {reinterpret_cast<const char *>(id.data()), id.size()};
}

// The original inspect() reads std::cin until EOF. Each complete request
// gets its own buffer, including a fresh EOF state, within this one process.
class Frame {
    std::istringstream stream;
    std::streambuf *saved;
public:
    explicit Frame(Bytes data)
        : stream(std::string(data)), saved(std::cin.rdbuf(stream.rdbuf())) {}
    ~Frame() { std::cin.rdbuf(saved); }
    Frame(const Frame &) = delete;
    Frame &operator=(const Frame &) = delete;
};

std::string evaluate(Bytes request) {
    require(request.size() > Digest{}.size());
    Bytes data = take(request, request.size() - Digest{}.size());
    Sha256 hash;
    const std::string binding = binary(hash.file(data));
    require(binding == request);
    require(take(data, sizeof magic) == Bytes(magic, sizeof magic));
    // The metadata digest binds the caller's ordered command masks.
    take(data, Digest{}.size());
    const auto count = integer(data);
    require(count && count <= max_groups);
    std::string answer = binding;
    answer.reserve((count + 2) * Digest{}.size());
    std::unordered_set<Bytes> names;
    Bytes selected;
    for (std::uint32_t i = 0; i < count; ++i) {
        const auto length = integer(data);
        const auto packet = take(data, length);
        auto fields = packet;
        require(field(fields) == "igcc-inputs-1");
        const auto header = field(fields);
        if (i == 0)
            selected = header;
        require(header == selected);
        const auto previous = names.size();
        while (!fields.empty()) {
            const auto name = field(fields);
            if (name != selected)
                require(names.size() < max_names && names.insert(name).second);
        }
        require(names.size() > previous);
        const Frame frame(packet);
        answer += binary(inspect());
    }
    require(data.empty());
    answer += binary(hash.file(answer));
    return answer;
}
} // namespace

int main() {
    try {
        std::ios::sync_with_stdio(false);
        std::cin.tie(nullptr);
        std::string request;
        std::array<char, 65536> block;
        for (;;) {
            auto &in = std::cin.read(block.data(), block.size());
            require(!in.bad());
            const auto n = static_cast<std::size_t>(in.gcount());
            require(n <= maximum - request.size());
            request.append(block.data(), n);
            if (in.eof())
                break;
            require(in.good() && n);
        }
        const std::string response = evaluate(request);
        return std::fwrite(response.data(), 1, response.size(), stdout) == response.size()
            && std::fflush(stdout) == 0 ? 0 : 1;
    } catch (...) {
        return 1;
    }
}
