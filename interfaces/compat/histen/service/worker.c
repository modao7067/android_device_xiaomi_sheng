#define _GNU_SOURCE
#include <signal.h>
#include <stdio.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <unistd.h>

int main(void) {
    const struct rlimit core = {0, 0}, files = {64, 64};
    if (!getuid() || !geteuid()) return 125;
    if (prctl(PR_SET_PDEATHSIG, SIGKILL, 0, 0, 0) || getppid() == 1 ||
        setrlimit(RLIMIT_CORE, &core) || setrlimit(RLIMIT_NOFILE, &files) ||
        prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0)) {
        perror("worker restrictions"); return 125;
    }
    char *const args[] = {"./render", "--stream", NULL};
    char *const env[] = {"LD_LIBRARY_PATH=./lib", NULL};
    execve(args[0], args, env);
    perror("exec render"); return 126;
}
