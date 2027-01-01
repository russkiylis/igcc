/* SPDX-License-Identifier: GPL-3.0-or-later
   Test-only client. All three arms share the same Ninja graph and compiler
   command. The benchmark supplies a private, freshly seeded CCACHE_DIR. */
#define main plain_or_session
#include "../../../launch/client.c"
#undef main

int main(int argc, char **argv) {
    const char *dir = getenv("CCACHE_DIR");
    if (!dir)
        return plain_or_session(argc, argv);
    if (argc < 2 || argv[1][0] != '/' || dir[0] != '/'
        || getenv("IGCC_LAB_SESSION") || !getenv("CCACHE_CONFIGPATH"))
        return 125;
    argv[0] = "/usr/bin/ccache";
    execv(argv[0], argv);
    return 126;
}
