/* SPDX-License-Identifier: Apache-2.0 */
#define _GNU_SOURCE
#include <errno.h>
#include <grp.h>
#include <stdio.h>
#include <sys/prctl.h>
#include <sys/stat.h>
#include <unistd.h>
int main(void) {
    if (geteuid() == 0) {
        if (setgroups(0, NULL) || setresgid(2000,2000,2000) || setresuid(2000,2000,2000)) { perror("drop ids"); return 125; }
    }
    if (getuid()!=2000 || getgid()!=2000 || prctl(PR_SET_NO_NEW_PRIVS,1,0,0,0)) return 125;
    umask(0077);
    fprintf(stderr,"renderer uid=%d gid=%d no_new_privs=%d\n",getuid(),getgid(),prctl(PR_GET_NO_NEW_PRIVS,0,0,0,0));
    char *args[]={"./render",NULL};
    char *env[]={"LD_LIBRARY_PATH=./lib",NULL};
    execve(args[0], args, env);
    perror("execve render"); return 126;
}