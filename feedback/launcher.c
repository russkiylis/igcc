// SPDX-License-Identifier: GPL-3.0-or-later
// Debian launcher for igcc-log. Start the Python event writer only on demand.
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <limits.h>
#include <signal.h>
#include <spawn.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#ifndef RECORDER
#define RECORDER "/usr/libexec/igcc-lab/igcc-log.py"
#endif
#define PYTHON "/usr/bin/python3"
enum { HALF = 32 * 1024 };

// Keep the old igcc-lab and Makefile test paths. Only the standalone
// package has a relocatable layout, for testing a plain dpkg-deb -x.
static char *recorder(void) {
#ifdef IGCC_LOG_STANDALONE
    static const char suffix[] = "/../libexec/igcc-log/igcc-log.py";
    static char path[PATH_MAX + sizeof suffix];
    ssize_t n = readlink("/proc/self/exe", path, PATH_MAX);
    if (n > 0 && n < PATH_MAX) {
        path[n] = '\0';
        char *base = strrchr(path, '/');
        if (base) {
            memcpy(base, suffix, sizeof suffix);
            return path;
        }
    }
    fputs("igcc-log: cannot locate the event writer via /proc/self/exe\n", stderr);
    return NULL;
#else
    return RECORDER;
#endif
}

struct capture {
    uint64_t count;
    unsigned char head[HALF], tail[HALF];
};

static volatile sig_atomic_t active;

static void forward(int number) {
    int saved = errno;
    sig_atomic_t target = active;
    if (target > 0)
        kill((pid_t)target, number);
    errno = saved;
}

static bool write_all(int fd, const void *data, size_t length) {
    const unsigned char *p = data;
    while (length) {
        ssize_t n = write(fd, p, length);
        if (n < 0 && errno == EINTR)
            continue;
        if (n <= 0)
            return false;
        p += n;
        length -= (size_t)n;
    }
    return true;
}

static size_t smaller(size_t a, size_t b) { return a < b ? a : b; }

// The tail is circular. No memmove of the preceding 32 KiB on short writes.
static void append(struct capture *c, const unsigned char *p, size_t length) {
    if (c->count < HALF) {
        size_t n = smaller(HALF - (size_t)c->count, length);
        memcpy(c->head + c->count, p, n);
        c->count += n;
        length -= n;
        p += n;
    }
    while (length) {
        size_t i = (size_t)(c->count % HALF);
        size_t n = smaller(HALF - i, length);
        memcpy(c->tail + i, p, n);
        c->count += n;
        length -= n;
        p += n;
    }
}

static bool send_sample(int fd, const struct capture *c) {
    size_t head = c->count < HALF ? (size_t)c->count : HALF;
    if (!write_all(fd, c->head, head))
        return false;
    if (c->count <= HALF)
        return true;
    if (c->count <= 2 * HALF)
        return write_all(fd, c->tail, (size_t)c->count - HALF);
    size_t i = (size_t)(c->count % HALF);
    return write_all(fd, c->tail + i, HALF - i) && write_all(fd, c->tail, i);
}

// An absent stdin, stdout or stderr in the launching process must stay absent.
static int channel(int fds[2]) {
    if (pipe2(fds, O_CLOEXEC) < 0)
        return errno;
    for (int i = 0; i < 2; ++i) {
        if (fds[i] > STDERR_FILENO)
            continue;
        int fd = fcntl(fds[i], F_DUPFD_CLOEXEC, 3);
        if (fd < 0) {
            int saved = errno;
            close(fds[0]);
            close(fds[1]);
            return saved;
        }
        close(fds[i]);
        fds[i] = fd;
    }
    return 0;
}

static int start(pid_t *pid, char **args, int input, int output, const sigset_t *mask) {
    posix_spawn_file_actions_t actions;
    posix_spawnattr_t attrs;
    int rc = posix_spawn_file_actions_init(&actions);
    if (rc)
        return rc;
    rc = posix_spawnattr_init(&attrs);
    if (!rc) {
        rc = posix_spawn_file_actions_adddup2(&actions, input, output);
        if (!rc && mask)
            rc = posix_spawnattr_setsigmask(&attrs, mask);
        if (!rc && mask)
            rc = posix_spawnattr_setflags(&attrs, POSIX_SPAWN_SETSIGMASK);
        if (!rc)
            rc = posix_spawnp(pid, args[0], &actions, &attrs, args, environ);
        posix_spawnattr_destroy(&attrs);
    }
    posix_spawn_file_actions_destroy(&actions);
    return rc;
}

static int collect(pid_t pid) {
    int status;
    pid_t result;
    do {
        result = waitpid(pid, &status, 0);
    } while (result < 0 && errno == EINTR);
    if (result < 0)
        return 125;
    return WIFSIGNALED(status) ? -WTERMSIG(status) : WEXITSTATUS(status);
}

static uint64_t now_ns(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t) < 0)
        return 0;
    return (uint64_t)t.tv_sec * UINT64_C(1000000000) + (uint64_t)t.tv_nsec;
}

static void record(char **args, int code, uint64_t duration, const struct capture *c) {
    args[2] = recorder();
    if (!args[2])
        return;
    char exit_text[32], time_text[32], count_text[32];
    snprintf(exit_text, sizeof exit_text, "%d", code);
    snprintf(time_text, sizeof time_text, "%" PRIu64, duration);
    snprintf(count_text, sizeof count_text, "%" PRIu64, c->count);
    args[3] = "--record-stream";
    args[4] = exit_text;
    args[5] = time_text;
    args[6] = count_text;
    int fds[2];
    int rc = channel(fds);
    if (!rc) {
        pid_t pid;
        rc = start(&pid, args, fds[0], STDIN_FILENO, NULL);
        close(fds[0]);
        if (!rc) {
            bool ok = send_sample(fds[1], c);
            close(fds[1]);
            int status = collect(pid);
            if (!ok || status)
                fprintf(stderr, "igcc-log: event writer failed (status %d)\n", status);
            return;
        }
        close(fds[1]);
    }
    fprintf(stderr, "igcc-log: could not launch the event writer: %s\n", strerror(rc));
}

static int relay(int code) {
    if (code >= 0)
        return code;
    int sig = -code;
    sigset_t one;
    sigemptyset(&one);
    sigaddset(&one, sig);
    if (sig != SIGKILL && sig != SIGSTOP)
        signal(sig, SIG_DFL);
    sigprocmask(SIG_UNBLOCK, &one, NULL);
    kill(getpid(), sig);
    return 128 + sig;
}

int main(int argc, char **argv) {
    char **args = calloc((size_t)argc + 7, sizeof *args);
    if (!args) {
        perror("igcc-log");
        return 125;
    }
    args[0] = PYTHON;
    args[1] = "-I";
    bool query = argc == 1 || !strcmp(argv[1], "--summary")
                 || (argc == 2 && !strcmp(argv[1], "--help"));
    memcpy(args + (query ? 3 : 7), argv + 1, (size_t)argc * sizeof *args);
    if (query) {
        args[2] = recorder();
        if (!args[2])
            return 125;
        execv(args[0], args);
        perror("igcc-log: could not run summary");
        return 125;
    }

    int fds[2];
    int rc = channel(fds);
    if (rc) {
        fprintf(stderr, "igcc-log: could not open stderr channel: %s\n", strerror(rc));
        return 125;
    }
    sigset_t block, prior;
    sigemptyset(&block);
    sigaddset(&block, SIGHUP);
    sigaddset(&block, SIGINT);
    sigaddset(&block, SIGTERM);
    if (sigprocmask(SIG_BLOCK, &block, &prior) < 0) {
        perror("igcc-log");
        return 125;
    }
    uint64_t start_time = now_ns();
    pid_t pid;
    rc = start(&pid, argv + 1, fds[1], STDERR_FILENO, &prior);
    close(fds[1]);
    if (rc) {
        close(fds[0]);
        fprintf(stderr, "igcc-log: %s: %s\n", argv[1], strerror(rc));
        return rc == ENOENT ? 127 : 126;
    }
    active = pid;
    struct sigaction handler = { .sa_handler = forward };
    sigemptyset(&handler.sa_mask);
    sigaction(SIGHUP, &handler, NULL);
    sigaction(SIGINT, &handler, NULL);
    sigaction(SIGTERM, &handler, NULL);
    signal(SIGPIPE, SIG_IGN);
    sigprocmask(SIG_SETMASK, &prior, NULL);

    static unsigned char block_data[HALF];
    static struct capture data;
    bool writable = true;
    for (;;) {
        ssize_t n = read(fds[0], block_data, sizeof block_data);
        if (n < 0 && errno == EINTR)
            continue;
        if (n <= 0)
            break;
        if (writable)
            writable = write_all(STDERR_FILENO, block_data, (size_t)n);
        append(&data, block_data, (size_t)n);
    }
    close(fds[0]);
    int code = collect(pid);
    active = 0;
    const char *warnings = getenv("IGCC_LOG_WARNINGS");
    if (code || (data.count && warnings && !strcmp(warnings, "1")))
        record(args, code, now_ns() - start_time, &data);
    free(args);
    return relay(code);
}
