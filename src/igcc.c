/* SPDX-License-Identifier: GPL-3.0-or-later
 * Keep GCC responsible for parsing the command line and running its specs.
 * We only classify requests to decide when optional tools may be used.
 */
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <limits.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#ifndef FRONTENDS
#define FRONTENDS "/usr/libexec/igcc/14"
#endif
#ifndef CACHE_KEY
#define CACHE_KEY "development"
#endif

struct request {
    bool stock, no_link, no_cache, compile, md, mmd;
    bool custom_link, user_linker, debug, no_pipe, source;
    const char *input, *output;
    bool ambiguous_output;
    size_t objects;
};

static bool eq(const char *a, const char *b) { return strcmp(a, b) == 0; }
static bool starts(const char *s, const char *p) {
    return strncmp(s, p, strlen(p)) == 0;
}
static bool ends(const char *s, const char *suffix) {
    const size_t n = strlen(s), len = strlen(suffix);
    return n >= len && eq(s + n - len, suffix);
}
static bool enabled(const char *key) {
    const char *v = getenv(key);
    return v && eq(v, "1");
}
static _Noreturn void fail(const char *context) {
    const int status = errno == ENOENT ? 127 : 126;
    perror(context);
    exit(status);
}

static bool takes_value(const char *a) {
    static const char *const options[] = {
        "-o", "-x", "-MF", "-MT", "-MQ", "-I", "-D", "-U", "-L", "-l",
        "-include", "-imacros", "-isystem", "-idirafter", "-iquote",
        "-iprefix", "-iwithprefix", "-iwithprefixbefore", "-isysroot",
        "-Xassembler", "-Xpreprocessor", "--param", "-aux-info",
        "-dumpdir", "-dumpbase", "-dumpbase-ext"
    };
    for (size_t i = 0; i < sizeof(options)/sizeof(options[0]); ++i)
        if (eq(a, options[i])) return true;
    return false;
}

/* CMake 3.31 requests an ld depfile even for a plain executable.
   GCC splits -Wl on commas. Do not hide any further linker options. */
static bool link_depfile(const char *a) {
    const char prefix[] = "-Wl,--dependency-file=";
    if (!starts(a, prefix)) return false;
    const char *file = a + sizeof(prefix) - 1;
    return *file && strchr(file, ',') == NULL;
}

/* An unavailable home is common for build users. Do not let an optional
   cache break a valid GCC invocation. Check the closest existing parent
   without creating any directories or retrying a failed compilation. */
static bool writable_dir(const char *base, const char *suffix) {
    char path[PATH_MAX];
    if (!base || !*base) return false;
    const int n = snprintf(path, sizeof(path), "%s%s", base, suffix);
    if (n < 0 || (size_t)n >= sizeof(path)) return false;
    struct stat st;
    while (stat(path, &st) != 0) {
        if (errno != ENOENT || lstat(path, &st) == 0) return false;
        char *slash = strrchr(path, '/');
        if (!slash) return access(".", W_OK | X_OK) == 0;
        if (slash == path) return false;
        *slash = '\0';
    }
    return S_ISDIR(st.st_mode) && access(path, W_OK | X_OK) == 0;
}

static bool cache_available(void) {
    const char *tmp = getenv("CCACHE_TEMPDIR");
    if (tmp && !writable_dir(tmp, "")) return false;
    const char *dir = getenv("CCACHE_DIR");
    if (dir) return writable_dir(dir, "");
    const char *home = getenv("HOME");
    const char *xdg = getenv("XDG_CACHE_HOME");
    if (!home || !*home) return false;
    char legacy[PATH_MAX];
    const int n = snprintf(legacy, sizeof(legacy), "%s/.ccache", home);
    if (n < 0 || (size_t)n >= sizeof(legacy)) return false;
    if (!access(legacy, F_OK)) return writable_dir(legacy, "");
    if (xdg && *xdg) return writable_dir(xdg, "/ccache");
    return !access(home, X_OK) && writable_dir(home, "/.cache/ccache");
}

#ifdef IGCC_NATIVE
#include "native.h"
#else
/* GCC derives its installation prefix from argv[0], and the LTO wrapper
   must be able to execute that name again. Always give it an absolute
   path. Short names may be missing or refer to unrelated PATH entries. */
static char *driver_name(bool cxx, char *pinned) {
    char *name = cxx ? "/usr/bin/g++" : "/usr/bin/gcc";
    struct stat a, b;
    if (stat(name, &a) == 0 && stat(pinned, &b) == 0 &&
        a.st_dev == b.st_dev && a.st_ino == b.st_ino)
        return name;
    return pinned;
}
#endif

static struct request classify(int argc, char **argv) {
    struct request r = {0};
    for (int i = 1; i < argc; ++i) {
        const char *a = argv[i];
        /* A response file may contain more options, including -B and -fuse-ld.
           Leave expansion, nested files and their quoting to GCC itself. */
        /* Debian's native cc1s also emit nvptx offload metadata. A plain
           -fopenmp can request that table without an explicit -foffload. */
        if (*a == '@' || starts(a, "-B") || starts(a, "-fplugin") ||
            starts(a, "-fopenmp") ||
            starts(a, "-foffload") || starts(a, "-fopenacc") ||
            starts(a, "-specs") || starts(a, "--specs") || eq(a, "-wrapper") ||
            starts(a, "-fcompare-debug") || eq(a, "--")) {
            r.stock = true;
            break;
        }
        if (eq(a, "-c")) r.compile = r.no_link = true;
        if (eq(a, "-MD")) r.md = true;
        if (eq(a, "-MMD")) r.mmd = true;
        if (starts(a, "-g")) r.debug = !eq(a, "-g0");
        if (eq(a, "-pipe") || starts(a, "-Wa,") || eq(a, "-Xassembler") ||
            starts(a, "-x") ||
            ends(a, ".s") || ends(a, ".S") || ends(a, ".sx"))
            r.no_pipe = true;
        if (eq(a, "-E") || eq(a, "-S") || eq(a, "-M") || eq(a, "-MM") ||
            eq(a, "-fsyntax-only") ||
            starts(a, "-print-") || starts(a, "-dumpversion") ||
            starts(a, "-dumpfullversion") || eq(a, "-dumpmachine") ||
            eq(a, "-dumpspecs") || starts(a, "--help") || eq(a, "--version"))
            r.no_link = r.no_cache = true;
        if (starts(a, "-fuse-ld=")) r.user_linker = true;
        if ((starts(a, "-Wl,") && !link_depfile(a)) ||
            starts(a, "-T") || eq(a, "-Xlinker") ||
            starts(a, "-l") || starts(a, "-L") || ends(a, ".a") ||
            starts(a, "-static") || starts(a, "-nostdlib") || eq(a, "-r") ||
            eq(a, "-no-pie") || eq(a, "-nostartfiles") || eq(a, "-nodefaultlibs") ||
            starts(a, "-flto") || starts(a, "--sysroot") || starts(a, "-fsanitize") ||
            starts(a, "-fuse-linker-plugin") ||
            eq(a, "-shared") || eq(a, "-e") || eq(a, "-s"))
            r.custom_link = true;
        if (eq(a, "-") || eq(a, "-v") || eq(a, "-###") ||
            eq(a, "-no-integrated-cpp") || eq(a, "--no-integrated-cpp") ||
            starts(a, "-save-temps") || starts(a, "--save-temps") ||
            starts(a, "-ftime") || starts(a, "-fdump") || starts(a, "-fprofile") ||
            starts(a, "-fauto-profile") || starts(a, "-fmodules") ||
            starts(a, "-fopt-info") || starts(a, "-fdiagnostics-format=") ||
            starts(a, "-fstack-usage") || starts(a, "-fcallgraph-info") ||
            starts(a, "-frepo") || starts(a, "-aux-info") || eq(a, "-H") ||
            starts(a, "-Wp,") || eq(a, "-Xpreprocessor") || eq(a, "--coverage") ||
            eq(a, "-ftest-coverage") || starts(a, "-include") ||
            ends(a, "-header") || ends(a, ".h") || ends(a, ".hpp"))
            r.no_cache = true;
        if (takes_value(a) && i + 1 < argc) {
            if (argv[i+1][0] == '@') r.stock = true;
            if (eq(a, "-o")) {
                r.ambiguous_output = r.output != NULL;
                r.output = argv[i+1];
            }
            if (eq(a, "-x") && ends(argv[i+1], "-header")) r.no_cache = true;
            ++i;
        } else if (*a != '-' && ends(a, ".o")) {
            ++r.objects;
        } else if (*a != '-' && (ends(a, ".c") || ends(a, ".C") ||
                   ends(a, ".cpp") || ends(a, ".cc") || ends(a, ".cxx") ||
                   ends(a, ".c++"))) {
            r.input = r.source ? NULL : a;
            r.source = true;
        }
    }
    return r;
}

/* A newer source usually causes a real miss. Avoid paying for a second
   preprocessing pass then. File dates only select the lookup strategy.
   The cache still has to validate its entries in either mode. */
static bool source_newer(const struct request *r) {
    struct stat src, obj;
    if (!r->input || !r->output || r->ambiguous_output ||
        stat(r->output, &obj) || !S_ISREG(obj.st_mode) ||
        stat(r->input, &src) || !S_ISREG(src.st_mode))
        return false;
    if (src.st_mtime != obj.st_mtime)
        return src.st_mtime > obj.st_mtime;
#if defined(__APPLE__) && !defined(_DARWIN_C_SOURCE)
    return src.st_mtimensec > obj.st_mtimensec;
#elif defined(__APPLE__)
    return src.st_mtimespec.tv_nsec > obj.st_mtimespec.tv_nsec;
#else
    return src.st_mtim.tv_nsec > obj.st_mtim.tv_nsec;
#endif
}

#ifndef IGCC_NATIVE
/* On small links the parallel linker's startup cost can exceed the gain.
   Stop inspecting input metadata as soon as there is enough work. */
static bool large_link(int argc, char **argv) {
    off_t remaining = 1024 * 1024;
    for (int i = 1; i < argc; ++i) {
        if (takes_value(argv[i])) {
            ++i;
        } else if (argv[i][0] != '-' && ends(argv[i], ".o")) {
            struct stat st;
            if (stat(argv[i], &st) == 0 && S_ISREG(st.st_mode)) {
                remaining -= st.st_size;
                if (remaining <= 0) return true;
            }
        }
    }
    return false;
}

#endif

int main(int argc, char **argv) {
    if (argc < 1) return 1;
    const char *base = strrchr(argv[0], '/');
    base = base ? base + 1 : argv[0];
#ifdef IGCC_NATIVE
    bool native;
    char *driver = select_native(base, &native);
    argv[0] = driver;
    if (!native) {
        /* A compatibility bin directory may itself contain igcc shims.
           Reject a direct loop, including symlinks and hard links. */
        struct stat self, other;
        if (stat("/proc/self/exe", &self) == 0 && stat(driver, &other) == 0 &&
            self.st_dev == other.st_dev && self.st_ino == other.st_ino) {
            fprintf(stderr, "igcc: refusing to run itself via %s\n", driver);
            return 126;
        }
        if (enabled("IGCC_TRACE"))
            fprintf(stderr, "igcc: driver=%s frontend=system cache=off pipe=gcc linker=gcc\n", driver);
        execv(driver, argv);
        fail(driver);
    }
#else
    const bool cxx = ends(base, "++");
    char *driver = cxx ? "/usr/bin/g++-14" : "/usr/bin/gcc-14";
    argv[0] = driver_name(cxx, driver);
#endif

    const struct request r = classify(argc, argv);
    const bool stock = r.stock || enabled("IGCC_DISABLE") ||
        getenv("GCC_EXEC_PREFIX") || getenv("COMPILER_PATH") ||
        getenv("DEPENDENCIES_OUTPUT") || getenv("SUNPRO_DEPENDENCIES");
    const char *cache_mode = getenv("IGCC_CACHE");
    /* On large header edits a direct miss can still yield a preprocessor
       hit. Keep the normal -MD eligibility and all bypass decisions. */
#ifdef IGCC_EDIT_DEFAULT
    if (!cache_mode) cache_mode = "adaptive";
#endif
    const bool full_deps = r.md && !r.mmd;
    const bool adaptive = cache_mode && eq(cache_mode, "adaptive");
    const bool fallback = adaptive || (cache_mode && eq(cache_mode, "preprocess"));
    const bool cache = !stock && r.compile && !r.no_cache &&
        !getenv("CCACHE_DISABLE") && !getenv("CCACHE_PREFIX") &&
        ((cache_mode && eq(cache_mode, "1")) ||
         (full_deps && (!cache_mode || eq(cache_mode, "auto") || fallback))) &&
        !access("/usr/bin/ccache", X_OK) && cache_available();
    const bool preprocess = cache && fallback && !(adaptive && source_newer(&r));
    const bool depend = full_deps && !preprocess;
    /* Debug info can make the intermediate assembly substantially larger.
       Keep special outputs, PCH, assembler flags and explicit pipelines intact. */
    const char *pipe_mode = getenv("IGCC_PIPE");
    const bool simple_build = r.source && !r.no_link && !r.custom_link && !r.user_linker;
    const bool pipeline = !stock && (r.compile || simple_build) && !r.no_cache && !r.no_pipe &&
        ((pipe_mode && eq(pipe_mode, "1")) ||
         (r.debug && (!pipe_mode || eq(pipe_mode, "auto"))));

    const char *link = getenv("IGCC_LD");
    char *link_arg = NULL;
    if (!stock && !r.no_link && !r.user_linker) {
        if (!link || eq(link, "auto")) {
            /* The mold shipped in Debian 13 cannot parse some GCC 16
               runtime linker scripts. An explicit choice still wins. */
#ifndef IGCC_NATIVE
            if (!r.custom_link && r.objects >= 8 && large_link(argc, argv) &&
                !access("/usr/bin/ld.mold", X_OK))
                link_arg = "-fuse-ld=mold";
#endif
        } else if (eq(link, "mold")) link_arg = "-fuse-ld=mold";
        else if (eq(link, "bfd")) link_arg = "-fuse-ld=bfd";
        else if (eq(link, "gold")) link_arg = "-fuse-ld=gold";
        else if (eq(link, "lld")) link_arg = "-fuse-ld=lld";
        else if (!eq(link, "system")) {
            fprintf(stderr, "igcc: IGCC_LD must be auto, system, mold, bfd, gold or lld\n");
            return 2;
        }
    }
#ifdef IGCC_NATIVE
    const char *frontend = IGCC_NATIVE_PREFIX;
#else
    if (!stock && setenv("COMPILER_PATH", FRONTENDS, 1)) fail("igcc: COMPILER_PATH");
    const char *frontend = stock ? "system" : FRONTENDS;
#endif
    if (enabled("IGCC_TRACE"))
        fprintf(stderr, "igcc: driver=%s frontend=%s cache=%s pipe=%s linker=%s\n", driver,
                frontend, cache ? (depend ? "depend" : preprocess ? "preprocess" : "on") : "off",
                pipeline ? "added" : "gcc",
                link_arg ? link_arg : (r.no_link ? "none" : "gcc"));

    if (!cache && !link_arg && !pipeline) {
        execv(driver, argv);
        fail(driver);
    }
    /* Prepend instead of appending options: never consume a trailing -o. */
    char **args = calloc((size_t)argc + 6, sizeof(*args));
    if (!args) fail("igcc: calloc");
    size_t n = 0;
    if (cache) {
        const char *ns = getenv("CCACHE_NAMESPACE");
        const char prefix[] = "igcc-" CACHE_KEY ":";
        char *key = malloc(sizeof(prefix) + (ns ? strlen(ns) : 0));
        if (!key) fail("igcc: malloc");
        strcpy(key, prefix);
        if (ns) strcat(key, ns);
        if (setenv("CCACHE_NAMESPACE", key, 1)) fail("igcc: CCACHE_NAMESPACE");
        free(key);
        args[n++] = "/usr/bin/ccache";
        args[n++] = depend ? "depend_mode=true" : "depend_mode=false";
        /* On a real miss keep GCC's original input, including macro contexts
           used in diagnostics, even if a local ccache config disables CPP2. */
        if (preprocess) args[n++] = "run_second_cpp=true";
        args[n++] = argv[0];
    } else {
        args[n++] = argv[0];
    }
    if (link_arg) args[n++] = link_arg;
    if (pipeline) args[n++] = "-pipe";
    memcpy(args + n, argv + 1, (size_t)argc * sizeof(*args));
    char *program = cache ? args[0] : driver;
    execv(program, args);
    fail(program);
}
