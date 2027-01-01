// SPDX-License-Identifier: GPL-3.0-or-later
// A single child writes A. The parent seals the descriptor before the next
// fork. Replay never reads or changes a shared stream offset.
static const unsigned char *igcc_mapping;
static size_t igcc_mapping_size, igcc_cursor;

static bool igcc_map(int fd, size_t size) {
    if (igcc_mapping || igcc_cursor || !size || size >= (1u << 27)) return false;
    void *raw = mmap(nullptr, size, PROT_READ, MAP_PRIVATE, fd, 0);
    if (raw == MAP_FAILED) return false;
    igcc_mapping = static_cast<const unsigned char *>(raw);
    igcc_mapping_size = size;
    return true;
}

static bool igcc_unmap() {
    if (!igcc_mapping || munmap(const_cast<unsigned char *>(igcc_mapping), igcc_mapping_size))
        return false;
    igcc_mapping = nullptr;
    igcc_mapping_size = igcc_cursor = 0;
    return true;
}

static const unsigned char *igcc_take(size_t count) {
    if (!igcc_mapping || !count || igcc_cursor > igcc_mapping_size
        || count > igcc_mapping_size - igcc_cursor) return nullptr;
    const auto *part = igcc_mapping + igcc_cursor;
    igcc_cursor += count;
    return part;
}

static bool igcc_next_frame(Frame &frame) {
    // A frame after a body of odd size is not naturally aligned.
    const auto *part = igcc_take(sizeof(frame));
    if (!part) return false;
    memcpy(&frame, part, sizeof(frame));
    return true;
}

static int igcc_descriptor(const char *name) {
    static constexpr char prefix[] = "/proc/self/fd/";
    if (!name || strncmp(name, prefix, sizeof(prefix)-1)) return -1;
    const char *p = name + sizeof(prefix)-1;
    if (*p < '1' || *p > '9') return -1;
    unsigned fd = 0;
    for (; *p; ++p) {
        unsigned d = *p - '0';
        if (d > 9 || fd > (INT_MAX - d) / 10) return -1;
        fd = fd*10 + d;
    }
    return fd >= 3 ? (int)fd : -1;
}

#ifdef __linux__
static FILE *igcc_open_bound(const char *name, bool fresh) {
    const int fd = igcc_descriptor(name);
    struct stat st;
    constexpr int required = F_SEAL_SEAL | F_SEAL_WRITE | F_SEAL_GROW | F_SEAL_SHRINK;
    if (fd < 0 || fstat(fd, &st) || !S_ISREG(st.st_mode) || st.st_nlink
        || st.st_uid != getuid() || fcntl(fd, F_GET_SEALS) != (fresh ? 0 : required))
        return nullptr;
    if (fresh) {
        if (st.st_size || lseek(fd, 0, SEEK_CUR) != 0) return nullptr;
    } else if (st.st_size <= 0 || !igcc_map(fd, st.st_size)) {
        return nullptr;
    }
    int copy = dup(fd);
    if (copy < 0) return nullptr;
    FILE *stream = fdopen(copy, fresh ? "wb" : "rb");
    if (!stream) close(copy);
    return stream;
}
#endif
