/* SPDX-License-Identifier: GPL-3.0-or-later */
/* A CMake C++ launcher. The local controller sees one invocation digest,
   never command text. Outside an active build this is a plain exec. */
#define _GNU_SOURCE 1
#include <errno.h>
#include <openssl/evp.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <sys/un.h>
#include <unistd.h>

static const char *const watched[] = {
#include "environment.inc"
    NULL
};

static int append(EVP_MD_CTX *ctx, const char *s) {
    return EVP_DigestUpdate(ctx, s, strlen(s) + 1) == 1;
}

static int identity(unsigned char *result, char **args) {
    char *cwd = getcwd(NULL, 0);
    if (!cwd) return 0;
    EVP_MD_CTX *ctx = EVP_MD_CTX_new();
    int ok = ctx && EVP_DigestInit_ex(ctx, EVP_sha256(), NULL) == 1
                 && append(ctx, cwd);
    free(cwd);
    for (size_t i = 0; ok && watched[i]; ++i) {
        const char *value = getenv(watched[i]);
        ok = append(ctx, value ? "1" : "0");
        if (ok && value) ok = append(ctx, value);
    }
    for (; ok && *args; ++args) ok = append(ctx, *args);
    unsigned len = 0;
    ok = ok && EVP_DigestFinal_ex(ctx, result, &len) == 1 && len == 32;
    EVP_MD_CTX_free(ctx);
    return ok;
}

static int connect_local(const char *path) {
    struct sockaddr_un a = { .sun_family = AF_UNIX };
    struct stat st;
    if (path[0] != '/' || strlen(path) >= sizeof(a.sun_path)
        || lstat(path, &st) || !S_ISSOCK(st.st_mode) || st.st_uid != geteuid())
        return -1;
    memcpy(a.sun_path, path, strlen(path) + 1);
    int fd = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
    if (fd < 0) return -1;
    struct timeval limit = { .tv_sec = 600 };
    struct ucred peer;
    socklen_t n = sizeof(peer);
    if (setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &limit, sizeof(limit))
        || setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &limit, sizeof(limit))
        || connect(fd, (const struct sockaddr *)&a, sizeof(a))
        || getsockopt(fd, SOL_SOCKET, SO_PEERCRED, &peer, &n)
        || n != sizeof(peer) || peer.uid != geteuid()) {
        close(fd);
        return -1;
    }
    return fd;
}

static int request(int fd, const unsigned char *digest) {
    size_t pos = 0;
    while (pos < 32) {
        ssize_t n = send(fd, digest + pos, 32 - pos, MSG_NOSIGNAL);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) return -1;
        pos += (size_t)n;
    }
    char reply;
    ssize_t n;
    do {
        n = recv(fd, &reply, 1, 0);
    } while (n < 0 && errno == EINTR);
    if (n != 1) return -1;
    if (reply == 'C') return 1;
    if (reply == 'D') return 0;
    return -1;
}

int main(int argc, char **argv) {
    if (argc < 2) {
        fputs("igcc-lab-launch: expected a compiler command\n", stderr);
        return 2;
    }
    const char *path = getenv("IGCC_LAB_SESSION");
    if (path && argc >= 11 && !strcmp(argv[argc-2], "-c")
        && argv[argc-1][0] == '/' && !strcmp(argv[argc-9], "-MD")) {
        unsigned char digest[32];
        int fd = identity(digest, argv + 1) ? connect_local(path) : -1;
        if (fd >= 0) {
            int outcome = request(fd, digest);
            close(fd);
            if (outcome == 1) return 0;
            if (outcome < 0) {
                /* The controller may still be writing. Never run two
                   compilers against one output after a lost reply. */
                fputs("igcc-lab-launch: session interrupted, rerun the build\n", stderr);
                return 1;
            }
        }
    }
    unsetenv("IGCC_LAB_SESSION");
    execvp(argv[1], argv + 1);
    int status = errno == ENOENT ? 127 : 126;
    perror("igcc-lab-launch: exec");
    return status;
}
