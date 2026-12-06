/* SPDX-License-Identifier: Apache-2.0 */
#include <signal.h>
#include <stdio.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <unistd.h>

/* The broker execs this Bionic entry point with an empty environment. */
int main(void) {
    if (!getuid() || !geteuid()) return 125;
    const struct rlimit core = {0, 0}, files = {64, 64};
    if (prctl(PR_SET_PDEATHSIG, SIGKILL, 0, 0, 0) || getppid() == 1 ||
        setrlimit(RLIMIT_CORE, &core) || setrlimit(RLIMIT_NOFILE, &files) ||
        prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0)) {
        perror("HVS worker restrictions");
        return 125;
    }
    char *const args[] = {"./hvs-worker", "--insert", NULL};
    char *const env[] = {"LD_LIBRARY_PATH=./lib", NULL};
    execve(args[0], args, env);
    perror("exec HVS worker");
    return 126;
}
