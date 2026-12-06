#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <poll.h>
#include <signal.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/signalfd.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <unistd.h>

#define INIT_PATH "/dev/socket/sheng_histen_hp"
#define BUNDLE "/vendor/bin/sheng-histen"
enum { MAX_WORKERS = 4 };

static int inherited_socket(void) {
    const char *value = getenv("ANDROID_SOCKET_sheng_histen_hp");
    char *end;
    if (!value || !*value) { errno = EINVAL; return -1; }
    long fd = strtol(value, &end, 10);
    if (*end || fd < 3 || fd > INT_MAX) { errno = EINVAL; return -1; }
    struct sockaddr_un addr = {0};
    socklen_t len = sizeof(addr);
    if (getsockname(fd, (struct sockaddr *)&addr, &len)) return -1;
    int type;
    socklen_t size = sizeof(type);
    if (getsockopt(fd, SOL_SOCKET, SO_TYPE, &type, &size)) return -1;
    if (type != SOCK_STREAM || addr.sun_family != AF_UNIX ||
        strncmp(addr.sun_path, INIT_PATH, sizeof(addr.sun_path))) { errno = EINVAL; return -1; }
    return (int)fd;
}

static void launch(int peer, const sigset_t *signals) {
    if (dup2(peer, 0) < 0 || dup2(peer, 1) < 0 || sigprocmask(SIG_UNBLOCK, signals, NULL)) _exit(124);
#ifdef __NR_close_range
    if (syscall(__NR_close_range, 3u, ~0u, 0) < 0)
#endif
    {
        long limit = sysconf(_SC_OPEN_MAX);
        if (limit < 0) _exit(124);
        for (long i = 3; i < limit; ++i) close((int)i);
    }
    char *const args[] = {"./sheng-histen-hp-launcher", NULL};
    char *const env[] = {NULL};
    execve(args[0], args, env);
    perror("exec HVS launcher");
    _exit(126);
}

static int serve(int listener) {
    sigset_t signals;
    sigemptyset(&signals);
    sigaddset(&signals, SIGCHLD);
    sigaddset(&signals, SIGTERM);
    sigaddset(&signals, SIGINT);
    if (sigprocmask(SIG_BLOCK, &signals, NULL)) return -1;
    int events = signalfd(-1, &signals, SFD_CLOEXEC);
    if (events < 0 || listen(listener, MAX_WORKERS)) return -1;
    int active = 0;
    for (;;) {
        struct pollfd fds[] = {{events, POLLIN, 0}, {active < MAX_WORKERS ? listener : -1, POLLIN, 0}};
        if (poll(fds, 2, -1) < 0) { if (errno == EINTR) continue; return -1; }
        if (fds[0].revents & POLLIN) {
            struct signalfd_siginfo info;
            if (read(events, &info, sizeof(info)) != sizeof(info)) return -1;
            if (info.ssi_signo != SIGCHLD) return 0;
            int status;
            while (waitpid(-1, &status, WNOHANG) > 0) {
                --active;
                if (status) fprintf(stderr, "Histen worker wait status %#x\n", status);
            }
        }
        if (fds[1].revents & (POLLERR | POLLHUP | POLLNVAL)) { errno = EIO; return -1; }
        if (!(fds[1].revents & POLLIN)) continue;
        int peer = accept4(listener, NULL, NULL, SOCK_CLOEXEC);
        if (peer < 0) { if (errno == EINTR || errno == ECONNABORTED) continue; return -1; }
        pid_t pid = fork();
        if (pid == 0) launch(peer, &signals);
        close(peer);
        if (pid < 0) return -1;
        ++active;
    }
}

int main(void) {
    if (!getuid() || !geteuid()) return 1;
    if (chdir(BUNDLE) || access("./sheng-histen-hp-launcher", X_OK)) { perror("bundle"); return 1; }
    int fd = inherited_socket();
    if (fd < 0) { perror("HVS listener"); return 1; }
    int rc = serve(fd);
    if (rc) perror("serve");
    close(fd);
    return rc != 0;
}
