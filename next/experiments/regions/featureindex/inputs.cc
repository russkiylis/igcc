// SPDX-License-Identifier: GPL-3.0-or-later
// One short-lived process over a caller-frozen, private set of absolute paths.
#include <openssl/evp.h>
#include <array>
#include <cerrno>
#include <climits>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <fcntl.h>
#include <iostream>
#include <memory>
#include <string_view>
#include <sys/stat.h>
#include <unistd.h>

namespace {
using Bytes = std::string_view;
using Digest = std::array<unsigned char, 32>;
using Name = std::array<char, PATH_MAX + 1>;
constexpr std::size_t limit = 64u << 20;

struct Refuse {};
void require(bool ok) {
    if (!ok)
        throw Refuse{};
}

class Sha256 {
    std::unique_ptr<EVP_MD_CTX, decltype(&EVP_MD_CTX_free)> context{
        EVP_MD_CTX_new(), EVP_MD_CTX_free};
public:
    Sha256() {
        require(context != nullptr);
        reset();
    }
    void reset() {
        require(EVP_DigestInit_ex(context.get(), EVP_sha256(), nullptr) == 1);
    }
    void add(const void *p, std::size_t n) {
        require(EVP_DigestUpdate(context.get(), p, n) == 1);
    }
    void tag(char c) { add(&c, 1); }
    void number(std::uint64_t n) {
        unsigned char out[8];
        for (int i = 7; i >= 0; --i, n >>= 8)
            out[i] = static_cast<unsigned char>(n);
        add(out, sizeof out);
    }
    void name(Bytes value) {
        number(value.size());
        add(value.data(), value.size());
    }
    Digest finish() {
        Digest result;
        unsigned n;
        require(EVP_DigestFinal_ex(context.get(), result.data(), &n) == 1 && n == result.size());
        return result;
    }
    Digest file(Bytes data) {
        reset();
        add(data.data(), data.size());
        return finish();
    }
};

// Distinguish a clean stream end from a missing delimiter or an empty field.
Bytes next(Name &buf) {
    auto &in = std::cin.getline(buf.data(), buf.size(), '\0');
    require(!in.bad());
    if (in.eof()) {
        require(in.gcount() == 0);
        return {};
    }
    require(in.good() && in.gcount() > 1);
    return {buf.data(), static_cast<std::size_t>(in.gcount() - 1)};
}

#ifdef __APPLE__
timespec modified(const struct stat &s) { return s.st_mtimespec; }
timespec changed(const struct stat &s) { return s.st_ctimespec; }
#else
timespec modified(const struct stat &s) { return s.st_mtim; }
timespec changed(const struct stat &s) { return s.st_ctim; }
#endif

bool equal_time(timespec a, timespec b) {
    return a.tv_sec == b.tv_sec && a.tv_nsec == b.tv_nsec;
}
bool same_file(const struct stat &a, const struct stat &b) {
    return a.st_dev == b.st_dev && a.st_ino == b.st_ino;
}
bool stable(const struct stat &a, const struct stat &b) {
    return same_file(a,b) && a.st_mode == b.st_mode && a.st_uid == b.st_uid
        && a.st_gid == b.st_gid && a.st_nlink == b.st_nlink && a.st_size == b.st_size
        && equal_time(modified(a),modified(b)) && equal_time(changed(a),changed(b));
}

class Reader {
    struct Handle {
        int fd;
        ~Handle() { if (fd >= 0) ::close(fd); }
    };
    std::size_t capacity = 1;
    std::unique_ptr<char[]> contents{new char[1]};
public:
    Bytes read(const char *path, const struct stat &before) {
        require(S_ISREG(before.st_mode) && before.st_size >= 0
                && static_cast<std::uint64_t>(before.st_size) <= limit);
        const auto size = static_cast<std::size_t>(before.st_size);
        if (size > capacity) {
            capacity = size;
            contents.reset(new char[capacity]);
        }
        // O_NONBLOCK prevents a replacement FIFO from blocking this open.
        Handle file{::open(path, O_RDONLY | O_CLOEXEC | O_NONBLOCK | O_NOCTTY)};
        struct stat now;
        require(file.fd >= 0 && ::fstat(file.fd,&now) == 0 && stable(before,now));
        std::size_t done = 0;
        while (done < size) {
            auto n = ::read(file.fd, contents.get()+done, size-done);
            if (n < 0 && errno == EINTR)
                continue;
            require(n > 0);
            done += static_cast<std::size_t>(n);
        }
        char extra;
        require(::read(file.fd,&extra,1) == 0);
        require(::fstat(file.fd,&now) == 0 && stable(before,now));
        require(::stat(path,&now) == 0 && stable(before,now));
        const Bytes bytes{contents.get(),size};
        require(bytes.find(".incbin") == Bytes::npos && bytes.find(".include ") == Bytes::npos
                && bytes.find("pragma GCC dependency") == Bytes::npos);
        return bytes;
    }
};

bool bom(Bytes text) {
    return text.size() >= 3 && text[0] == char(0xef) && text[1] == char(0xbb)
        && text[2] == char(0xbf);
}

Digest inspect() {
    Name header, paths[2], canonical;
    require(next(paths[0]) == "igcc-inputs-1");
    const Bytes selected = next(header);
    require(!selected.empty() && selected.front() == '/');
    struct stat target;
    require(::stat(header.data(),&target) == 0 && target.st_nlink == 1);
    Reader reader;
    Sha256 content, manifest;
    const auto target_data = reader.read(header.data(),target);
    require(!bom(target_data) && target_data.find("__TIMESTAMP__") == Bytes::npos);
    const auto target_digest = content.file(target_data);

    constexpr char version[] = "igcc-inputs-1";
    manifest.add(version, sizeof version);
    manifest.name(selected);
    Bytes last;
    bool present = false;
    for (unsigned i = 0; ; i ^= 1) {
        const Bytes path = next(paths[i]);
        if (path.empty())
            break;
        require(path.front() == '/' && path > last);
        last = path;
        manifest.name(path);
        struct stat st;
        if (::stat(path.data(),&st) != 0) {
            const int error = errno;
            require((error == ENOENT || error == ENOTDIR) && path != selected);
            manifest.tag(error == ENOENT ? 'N' : 'T');
            continue;
        }
        require(S_ISREG(st.st_mode) || S_ISDIR(st.st_mode));
        const bool chosen = same_file(st,target);
        if (path == selected) {
            require(chosen);
            present = true;
        }
        require(::realpath(path.data(),canonical.data()) != nullptr);
        struct stat resolved;
        require(::stat(canonical.data(),&resolved) == 0 && stable(st,resolved));
        manifest.tag(chosen ? 'S' : S_ISDIR(st.st_mode) ? 'D' : 'F');
        manifest.number(st.st_mode);
        manifest.number(st.st_uid);
        manifest.number(st.st_gid);
        manifest.number(st.st_dev);
        manifest.number(st.st_ino);
        manifest.name(canonical.data());
        if (chosen) {
            require(stable(target,st));
            continue;
        }
        if (S_ISDIR(st.st_mode))
            continue;

        Bytes bytes = reader.read(path.data(),st);
        const Digest raw = content.file(bytes);
        const bool strip = bom(bytes);
        if (strip)
            bytes.remove_prefix(3);
        if (bytes.size() == static_cast<std::size_t>(target.st_size))
            require((strip ? content.file(bytes) : raw) != target_digest);
        manifest.number(st.st_size);
        manifest.number(modified(st).tv_sec);
        manifest.number(modified(st).tv_nsec);
        manifest.add(raw.data(),raw.size());
    }
    struct stat final_target;
    require(present && ::stat(header.data(),&final_target) == 0 && stable(target,final_target));
    return manifest.finish();
}
} // namespace

int main() {
    try {
        std::ios::sync_with_stdio(false);
        std::cin.tie(nullptr);
        const Digest id = inspect();
        static constexpr char hex[] = "0123456789abcdef";
        char line[65];
        for (std::size_t i = 0; i < id.size(); ++i) {
            line[2*i] = hex[id[i] >> 4];
            line[2*i+1] = hex[id[i] & 15];
        }
        line[64] = '\n';
        return std::fwrite(line, 1, sizeof line, stdout) == sizeof line && std::fflush(stdout) == 0 ? 0 : 1;
    } catch (...) {
        return 1;
    }
}
