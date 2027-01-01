// SPDX-License-Identifier: GPL-3.0-or-later
// Verify the two GCC tool chains in a bounded streaming pass.  The parent
// supplies the trusted SHA-256 values and resolved absolute names. No path or
// file contents are printed, even on malformed requests.
#define main igcc_single_group_main
#include "../featureindex/inputs.cc"
#undef main
#include <algorithm>
#include <future>
#include <string>

namespace {
struct File {
    int fd;
    explicit File(const char *path)
        : fd(::open(path, O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK | O_NOCTTY)) {}
    ~File() { if (fd >= 0) ::close(fd); }
    File(const File &) = delete;
    File &operator=(const File &) = delete;
};

Digest decode(Bytes label) {
    require(label.size() == 64);
    auto nibble = [](unsigned char ch) -> unsigned {
        if ('0' <= ch && ch <= '9') return ch - '0';
        require('a' <= ch && ch <= 'f');
        return ch - 'a' + 10;
    };
    Digest result;
    for (std::size_t i = 0; i < result.size(); ++i)
        result[i] = (nibble(label[i*2]) << 4) | nibble(label[i*2+1]);
    return result;
}

void verify(const char *path, const Digest &want, char *buffer, std::size_t capacity) {
    require(path[0] == '/' && Bytes(path).size() < PATH_MAX);
    struct stat before, st;
    require(::lstat(path, &before) == 0 && S_ISREG(before.st_mode)
            && before.st_size > 0 && before.st_size <= (512ll << 20)
            && (before.st_mode & (S_IXUSR | S_IXGRP | S_IXOTH)) != 0);
    File file(path);
    require(file.fd >= 0 && ::fstat(file.fd, &st) == 0 && stable(before, st));
    Sha256 sum;
    auto remaining = static_cast<std::size_t>(before.st_size);
    while (remaining) {
        const auto count = ::read(file.fd, buffer, std::min(capacity, remaining));
        if (count < 0 && errno == EINTR) continue;
        require(count > 0);
        remaining -= static_cast<std::size_t>(count);
        sum.add(buffer, static_cast<std::size_t>(count));
    }
    require(::read(file.fd, buffer, 1) == 0 && sum.finish() == want);
    require(::fstat(file.fd, &st) == 0 && stable(before, st));
    require(::lstat(path, &st) == 0 && stable(before, st));
}
} // namespace

int main(int argc, char **argv) {
    try {
        require(argc >= 4 && argc <= 34 && argc % 2 == 0);
        const Bytes lanes(argv[1]);
        require(lanes == "1" || lanes == "2");
        const int width = lanes == "2" ? 2 : 1;
        auto task = [=](int i) {
            constexpr std::size_t block = 256u << 10;
            std::unique_ptr<char[]> buffer(new char[block]);
            for (; i < argc; i += 2 * width)
                verify(argv[i+1], decode(argv[i]), buffer.get(), block);
        };
        if (width == 2) {
            auto other = std::async(std::launch::async, task, 4);
            task(2);
            other.get();
        } else {
            task(2);
        }
        return 0;
    } catch (...) {
        return 2;
    }
}
