// SPDX-License-Identifier: GPL-3.0-or-later
// Only for the controlled, non-optimizing -S probe. These two processes
// never run backend passes in parallel. Retain the unmodified state at
// the first omission until we know that the speculative suffix is usable.
bool rollback;
unsigned through;

void span() {
    const auto start = expand_location(DECL_SOURCE_LOCATION(current_function_decl));
    const auto end = expand_location(cfun->function_end_locus);
    if (!start.file || !end.file || !main_input_filename || !start.line || end.line < start.line
        || strcmp(start.file, main_input_filename) || strcmp(end.file, main_input_filename))
        return;
    check(fprintf(events, "span %u %d %d\n", index_, start.line, end.line) > 0, "span");
}

bool checkpoint() {
    check(!skipped && allow_continue && data && replay, "invalid boundary");
    // The -S output is a fresh file in the experiment's temporary directory.
    // The recording is opened read-only, and no user build is ever connected.
    check(!fflush(nullptr), "flush");
    long cursor = ftell(asm_out_file);
    struct stat st;
    int output = fileno(asm_out_file);
    check(cursor >= 0 && output > STDERR_FILENO && fstat(output, &st) == 0
          && S_ISREG(st.st_mode) && st.st_nlink == 1 && st.st_size == cursor,
          "expected a private assembly file");
    FILE *messages = tmpfile();
    check(messages && fileno(messages) > STDERR_FILENO, "private diagnostics");

    pid_t pid = fork();
    if (pid < 0) {
        fclose(messages);
        return consistent(false, "fork unavailable");
    }
    if (!pid) {
        // Never interleave the child's diagnostics with the control.
        if (dup2(fileno(messages), STDERR_FILENO) < 0
            || dup2(fileno(messages), STDOUT_FILENO) < 0)
            _Exit(126);
        fclose(messages);
        return true;
    }
    int status = 0;
    pid_t waited;
    do { waited = waitpid(pid, &status, 0); } while (waited < 0 && errno == EINTR);
    check(waited == pid && WIFEXITED(status), "worker did not exit normally");
    check(fstat(fileno(messages), &st) == 0, "worker diagnostics");
    if (WEXITSTATUS(status) == 0 && st.st_size == 0) {
        // The child finished cc1plus and wrote all streams, including the
        // marker that prevents direct assembly. Do not run cleanup twice.
        _Exit(0);
    }

    // Only a documented refusal may resume. A crash, unexpected diagnostic
    // or filesystem error is a failed test, never a successful fast compile.
    check(WEXITSTATUS(status) == 125 && st.st_size > 0 && st.st_size < 256,
          "unexpected speculative exit");
    char msg[256] = {};
    check(pread(fileno(messages), msg, st.st_size, 0) == st.st_size, "diagnostics");
    fclose(messages);
    unsigned at = 0;
    int length = 0;
    check(sscanf(msg, "igcc experiment refused at %u: more than one GIMPLE difference\n%n",
                 &at, &length) == 1 && at > index_ && length == st.st_size, "unrecognized refusal");
    check(!ftruncate(output, cursor) && !fseek(asm_out_file, cursor, SEEK_SET)
          && ftell(asm_out_file) == cursor, "restore assembly");
    bool ok = consistent(false, "rolled back");
    check(!ok && fprintf(events, "rollback %u %u %ld\n", index_, at, cursor) > 0, "rollback");
    return false;
}
