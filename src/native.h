/* SPDX-License-Identifier: GPL-3.0-or-later
 * Select a complete GCC installation. C++ dialects remain GCC's decision.
 * argv[0] must be the real absolute driver name for LTO and relative paths.
 */
#ifndef IGCC_NATIVE_PREFIX
#define IGCC_NATIVE_PREFIX "/usr/lib/igcc/toolchains/16"
#endif

static char *select_native(const char *base, bool *native) {
    const char *suffix = strrchr(base, '-');
    const size_t name_len = suffix ? (size_t)(suffix - base) : strlen(base);
    const bool cxx = name_len >= 2 && !memcmp(base + name_len - 2, "++", 2);
    const char *tool = cxx ? "g++" : "gcc";
    const char *version = suffix ? suffix + 1 : getenv("IGCC_GCC");
    *native = false;
    if (enabled("IGCC_DISABLE") || (version && eq(version, "system")))
        return cxx ? "/usr/bin/g++" : "/usr/bin/gcc";
    if (!version || !*version || eq(version, "16")) {
        *native = true;
        return cxx ? IGCC_NATIVE_PREFIX "/bin/g++" : IGCC_NATIVE_PREFIX "/bin/gcc";
    }
    if (!eq(version, "13") && !eq(version, "14") && !eq(version, "15")) {
        fprintf(stderr, "igcc: IGCC_GCC must be 13, 14, 15, 16 or system\n");
        exit(2);
    }

    /* Optional path for relocatable, unpacked Debian toolchains. Do not
       search PATH, which can include the igcc compatibility shims. */
    const char *bin = getenv("IGCC_COMPAT_BIN");
    if (!bin || !*bin) bin = "/usr/bin";
    if (*bin != '/') {
        fprintf(stderr, "igcc: IGCC_COMPAT_BIN must be an absolute path\n");
        exit(2);
    }
    static char path[PATH_MAX];
    int n = snprintf(path, sizeof(path), "%s/%s-%s", bin, tool, version);
    if (n < 0 || (size_t)n >= sizeof(path)) {
        errno = ENAMETOOLONG;
        fail("igcc: compiler path");
    }
    if (access(path, X_OK)) {
        fprintf(stderr, "igcc: cannot run %s (%s). Install %s-%s or set IGCC_COMPAT_BIN.\n",
                path, strerror(errno), tool, version);
        exit(127);
    }
    return path;
}
