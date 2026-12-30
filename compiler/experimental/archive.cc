// SPDX-License-Identifier: GPL-3.0-or-later
// Create one deterministic GNU archive for trusted local CMake object files.
// This experiment neither updates existing files nor handles arbitrary ar options.
#include <algorithm>
#include <array>
#include <cerrno>
#include <charconv>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fcntl.h>
#include <string>
#include <string_view>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/uio.h>
#include <unistd.h>
#include <vector>

namespace {
using bytes = std::string_view;
using u32 = std::uint32_t;
using u64 = std::uint64_t;

struct unsupported { const char *why; };
struct write_error { int code; };

void require(bool condition, const char *why) {
  if (!condition) throw unsupported{why};
}

// ELF64 little-endian fields. Access via memcpy, including unaligned input.
template<class T> T field(bytes data, size_t pos) {
  require(pos <= data.size() && sizeof(T) <= data.size() - pos, "short field");
  T result;
  std::memcpy(&result, data.data() + pos, sizeof result);
  return result;
}
u32 word(bytes d, size_t pos) { return field<u32>(d, pos); }
unsigned half(bytes d, size_t pos) { return field<std::uint16_t>(d, pos); }
u64 wide(bytes d, size_t pos) { return field<u64>(d, pos); }

bytes text(bytes table, size_t offset) {
  require(offset < table.size(), "name outside string table");
  size_t end = table.find('\0', offset);
  require(end != bytes::npos, "unterminated name");
  return table.substr(offset, end - offset);
}

struct member {
  bytes name, data;
  std::string tag;
  u64 offset = 0;

  member() = default;
  member(const member &) = delete;
  member &operator=(const member &) = delete;
  ~member() {
    if (!data.empty()) munmap(const_cast<char *>(data.data()), data.size());
  }

  void open_object(const char *path) {
    name = path;
    name.remove_prefix(name.rfind('/') + 1);
    require(!name.empty() && name.size() <= 255 &&
            name.find_first_of("\r\n") == bytes::npos, "unsupported filename");
    int fd = open(path, O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK);
    require(fd >= 0, "open input");
    struct stat st{};
    if (fstat(fd, &st) || !S_ISREG(st.st_mode) || st.st_size < 64 ||
        st.st_size > 512 * 1024 * 1024 || (st.st_mode & 0111)) {
      close(fd);
      throw unsupported{"expected ordinary object"};
    }
    void *p = mmap(nullptr, st.st_size, PROT_READ, MAP_PRIVATE, fd, 0);
    close(fd);
    require(p != MAP_FAILED, "map object");
    data = bytes(static_cast<const char *>(p), st.st_size);
  }

  bytes contents(bytes header) const {
    u64 start = wide(header, 24), size = wide(header, 32);
    require(start <= data.size() && size <= data.size() - start, "section range");
    return data.substr(start, size);
  }
};

struct symbol { bytes name; const member *owner; };

struct archive {
  std::vector<member> files;
  std::vector<symbol> symbols;
  std::string extended, front;
  u64 index_size = 4;
  unsigned machine = 0;
  explicit archive(size_t count): files(count) {}

  void scan(const member &m) {
    bytes data = m.data;
    require(data.substr(0, 7) == bytes("\177ELF\2\1\1", 7) &&
            (data[7] == 0 || data[7] == 3) && half(data, 16) == 1 &&
            word(data, 20) == 1 && half(data, 52) == 64 && half(data, 58) == 64,
            "expected ELF64 LE relocatable");
    if (!machine) machine = half(data, 18);
    require((machine == 62 || machine == 183) && machine == half(data, 18),
            "unsupported or mixed machine");
    unsigned count = half(data, 60), names = half(data, 62);
    u64 base = wide(data, 40);
    require(base >= 64 && base < data.size() && count > 1 && count < 0xff00 &&
            count <= (data.size() - base) / 64 && names > 0 && names < count,
            "section headers");
    auto section = [&](unsigned n) { return data.substr(base + 64 * n, 64); };
    require(word(section(names), 4) == 3, "section names");
    bytes labels = m.contents(section(names)), symtab;
    for (unsigned i = 1; i < count; ++i) {
      bytes h = section(i);
      bytes label = text(labels, word(h, 0));
      require(label.substr(0, 8) != ".gnu.lto" && label.substr(0, 6) != ".llvm."
              && label != ".llvmbc", "plugin object");
      if (word(h, 4) == 2) {
        require(symtab.empty(), "multiple symbol tables");
        symtab = h;
      }
    }
    require(!symtab.empty() && wide(symtab, 56) == 24, "symbol table");
    u32 strings = word(symtab, 40);
    require(strings && strings < count && word(section(strings), 4) == 3, "symbol names");
    bytes table = m.contents(symtab), str = m.contents(section(strings));
    size_t first = word(symtab, 44);
    require(table.size() % 24 == 0 && first && first <= table.size() / 24, "symbol bounds");
    for (size_t off = first * 24; off < table.size(); off += 24) {
      bytes row = table.substr(off, 24);
      unsigned index = half(row, 6);
      if (!index) continue;  // SHN_UNDEF
      unsigned binding = static_cast<unsigned char>(row[4]) >> 4;
      require((binding == 1 || binding == 2 || binding == 10) &&
              (index < count || index == 0xfff1 || index == 0xfff2), "symbol kind");
      bytes key = text(str, word(row, 0));
      require(!key.empty(), "empty defined name");
      index_size += key.size() + 5;
      require(index_size <= 64 * 1024 * 1024 && symbols.size() < 2000000, "large index");
      symbols.push_back({key, &m});
    }
  }

  static void header(std::string &dst, bytes name, u64 size, bytes mode) {
    std::array<char,60> h;
    h.fill(' ');
    require(name.size() <= 16 && mode.size() < 8, "header fields");
    std::copy(name.begin(), name.end(), h.begin());
    if (!mode.empty()) {
      h[16] = h[28] = h[34] = '0';
      std::copy(mode.begin(), mode.end(), h.begin() + 40);
    }
    auto end = std::to_chars(h.data() + 48, h.data() + 58, size);
    require(end.ec == std::errc{}, "archive size field");
    h[58] = '\x60';
    h[59] = '\n';
    dst.append(h.data(), h.size());
  }

  void big(u32 number) {
    for (int shift = 24; shift >= 0; shift -= 8)
      front += static_cast<char>(number >> shift);
  }

  void prepare(char **names) {
    require(sizeof(size_t) >= 8 && __BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__, "host");
    u64 length = 0;
    for (auto &m : files) {
      m.open_object(*names++);
      length += 60 + m.data.size() + (m.data.size() & 1);
      require(length <= UINT32_MAX, "64-bit index");
      scan(m);
      if (m.name.size() > 15) {
        m.tag = "/" + std::to_string(extended.size());
        extended.append(m.name);
        extended.append("/\n");
      } else {
        m.tag = m.name;
        m.tag += "/";
      }
    }
    require(!symbols.empty(), "no public definitions");
    if (extended.size() & 1) extended += '\n';
    index_size += index_size & 1;
    u64 start = 8 + 60 + index_size + (extended.empty() ? 0 : 60 + extended.size());
    require(length + start <= UINT32_MAX, "archive too large");
    u64 cursor = start;
    for (auto &m : files) {
      m.offset = cursor;
      cursor += 60 + m.data.size() + (m.data.size() & 1);
      std::string h;
      header(h, m.tag, m.data.size(), "644");
      m.tag.swap(h);
    }
    front.reserve(start);
    front = "!<arch>\n";
    header(front, "/", index_size, "0");
    big(static_cast<u32>(symbols.size()));
    for (auto s : symbols) big(static_cast<u32>(s.owner->offset));
    for (auto s : symbols) {
      front.append(s.name);
      front += '\0';
    }
    if (front.size() & 1) front += '\0';
    if (!extended.empty()) {
      header(front, "//", extended.size(), "");
      front.append(extended);
    }
    require(front.size() == start, "index size mismatch");
  }

  void save(const char *path) {
    std::vector<iovec> pieces;
    pieces.reserve(files.size() * 3 + 1);
    auto add = [&](bytes view) {
      pieces.push_back({const_cast<char *>(view.data()), view.size()});
    };
    add(front);
    for (auto &m : files) {
      add(m.tag);
      add(m.data);
      if (m.data.size() & 1) add("\n");
    }
    int fd = open(path, O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0666);
    if (fd < 0) throw write_error{errno};
    size_t i = 0;
    while (i < pieces.size()) {
      ssize_t n = writev(fd, &pieces[i], std::min<size_t>(pieces.size() - i, 128));
      if (n < 0 && errno == EINTR) continue;
      if (n <= 0) {
        int code = n ? errno : EIO;
        close(fd);
        unlink(path);
        throw write_error{code};
      }
      size_t remaining = static_cast<size_t>(n);
      while (remaining >= pieces[i].iov_len) {
        remaining -= pieces[i++].iov_len;
        if (!remaining) break;
      }
      if (remaining) {
        auto &piece = pieces[i];
        piece.iov_base = static_cast<char *>(piece.iov_base) + remaining;
        piece.iov_len -= remaining;
      }
    }
    if (close(fd)) {
      int code = errno;
      unlink(path);
      throw write_error{code};
    }
  }
};
} // namespace

int main(int argc, char **argv) {
  const bool strict = argc > 1 && bytes(argv[1]) == "--native";
  const int target = strict ? 2 : 1;
  if (argc < target + 2) {
    std::fputs("usage: igcc-archive [--native] NEW.a INPUT.o ...\n", stderr);
    return 2;
  }
  for (int i = target; i < argc; ++i) {
    if (argv[i][0] == '@' || argv[i][0] == '-' || !argv[i][0]) {
      std::fputs("igcc-archive: use plain paths without options\n", stderr);
      return 2;
    }
  }
  try {
    struct stat st{};
    if (!lstat(argv[target], &st) || errno != ENOENT) throw write_error{EEXIST};
    size_t count = argc - target - 1;
    require(count <= 4096, "member count");
    archive a(count);
    a.prepare(argv + target + 1);
    a.save(argv[target]);
    return 0;
  } catch (const unsupported &e) {
    if (strict) {
      std::fprintf(stderr,"igcc-archive: unsupported: %s\n", e.why);
      return 125;
    }
    std::fprintf(stderr, "igcc-archive: using GNU ar (%s)\n", e.why);
    std::vector<char *> args{const_cast<char *>("ar"),const_cast<char *>("qcsD")};
    args.insert(args.end(), argv + target, argv + argc + 1);
    execv("/usr/bin/ar", args.data());
    std::perror("igcc-archive: /usr/bin/ar");
  } catch (const write_error &e) {
    std::fprintf(stderr, "igcc-archive: %s: %s\n", argv[target], std::strerror(e.code));
  } catch (const std::bad_alloc &) {
    std::fputs("igcc-archive: allocation failure\n", stderr);
  }
  return 1;
}
