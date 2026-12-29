// SPDX-License-Identifier: GPL-3.0-or-later
// Standalone -S experiment, never used in an installed compiler.
// The parent waits while each worker emits its own normal or partial stream.
static bool edited;
static bool started;

static void pause_before_expansion() {
    check(!started && !optimize && !fflush(asm_out_file),"invalid checkpoint");
    started=true;
    const long bytes=ftell(asm_out_file);
    check(bytes>=0 && !ferror(asm_out_file),"non-seekable output");
    const int fd=fileno(asm_out_file);
    struct stat s{};
    check(fd>=0 && !fstat(fd,&s) && S_ISREG(s.st_mode) && s.st_size==bytes,"assembly position");
    check(printf("ready %d 1 %ld\n",int(getpid()),bytes)>0 && !fflush(stdout),"ready");
    bool new_file=true;
    for (;;) {
        char mode=0;
        ssize_t n;
        do { n=read(STDIN_FILENO,&mode,1); } while (n<0 && errno==EINTR);
        if (!n || (n==1 && mode=='q')) _Exit(0);
        check(n==1 && mode==(new_file?'b':'e'),"unexpected parent request");
        check(!ftruncate(fd,bytes) && lseek(fd,bytes,SEEK_SET)==bytes && !fseek(asm_out_file,bytes,SEEK_SET)
              && lseek(fd,0,SEEK_CUR)==bytes,"reset assembly");
        pid_t pid=fork();
        check(pid>=0,"fork");
        if (!pid) {
            edited=!new_file;
            return;
        }
        int status=0;
        struct rusage use{};
        pid_t r;
        do { r=wait4(pid,&status,0,&use); } while (r<0 && errno==EINTR);
        check(r==pid && WIFEXITED(status),"worker stopped");
        check(printf("done %d %ld %ld\n",WEXITSTATUS(status),use.ru_maxrss,use.ru_minflt)>0 &&
              !fflush(stdout),"reply");
        check(WEXITSTATUS(status)==0,"worker refused");
        new_file=false;
    }
}
