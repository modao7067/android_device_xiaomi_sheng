#include "transport.h"
#include "../protocol.h"
#include <errno.h>
#include <poll.h>
#include <stddef.h>
#include <string.h>
#include <sys/eventfd.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <time.h>
#include <unistd.h>

_Static_assert(ATOMIC_INT_LOCK_FREE == 2 && ATOMIC_BOOL_LOCK_FREE == 2,
               "audio callback requires lock-free atomics");
enum { COLD_MS = 2500, HOT_MS = 50, RETRY_MS = 100 };
static const struct sockaddr_un endpoint = {
    .sun_family = AF_UNIX, .sun_path = "/dev/socket/sheng_histen_hp"};

// A single producer and a single consumer own opposite cursors of each ring.
static bool push(Queue *q, uint64_t seq, const float *pcm) {
  unsigned h = atomic_load_explicit(&q->head, memory_order_relaxed);
  if (h - atomic_load_explicit(&q->tail, memory_order_acquire) == CAPACITY)
    return false;
  Packet *p = &q->slots[h % CAPACITY];
  p->seq = seq;
  memcpy(p->pcm, pcm, sizeof(p->pcm));
  atomic_store_explicit(&q->head, h + 1, memory_order_release);
  return true;
}
static const Packet *front(Queue *q) {
  unsigned i = atomic_load_explicit(&q->tail, memory_order_relaxed);
  if (i == atomic_load_explicit(&q->head, memory_order_acquire))
    return NULL;
  return &q->slots[i % CAPACITY];
}
static void pop(Queue *q) {
  unsigned i = atomic_load_explicit(&q->tail, memory_order_relaxed);
  atomic_store_explicit(&q->tail, i + 1, memory_order_release);
}
static void wake_worker(Transport *t) {
  uint64_t one = 1;
  (void)write(t->wake, &one, sizeof(one));
}
void transport_submit(Transport *t, uint64_t seq, const float *pcm) {
  if (atomic_load_explicit(&t->ready, memory_order_acquire) &&
      push(&t->requests, seq, pcm))
    wake_worker(t);
}
bool transport_receive(Transport *t, uint64_t seq, float *pcm) {
  for (unsigned i = 0; i < CAPACITY; ++i) {
    const Packet *p = front(&t->replies);
    if (!p || p->seq > seq)
      break;
    bool match = p->seq == seq;
    if (match)
      memcpy(pcm, p->pcm, sizeof(p->pcm));
    pop(&t->replies);
    if (match)
      return true;
  }
  return false;
}
static int64_t millis(void) {
  struct timespec ts;
  clock_gettime(CLOCK_MONOTONIC, &ts);
  return (int64_t)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
}
// Socket operations and waits live exclusively on the worker. The eventfd
// interrupts both a stalled exchange and the retry delay when stopping.
static int wait_for(Transport *t, int fd, short events, int64_t deadline) {
  // With a connected but idle socket, a wake means new work and readable
  // socket data means EOF or an unsolicited reply (both invalidate framing).
  bool idle = fd >= 0 && events == 0;
  struct pollfd fds[] = {{t->wake, POLLIN, 0}, {fd, idle ? POLLIN : events, 0}};
  while (!atomic_load(&t->stopping)) {
    int64_t left = deadline - millis();
    if (left <= 0)
      return 0;
    int rc = poll(fds, 2, (int)left);
    if (rc < 0 && errno == EINTR)
      continue;
    if (rc <= 0)
      return rc;
    if (idle && fds[1].revents)
      return -1;
    if (fds[0].revents) {
      uint64_t n;
      (void)read(t->wake, &n, sizeof(n));
      if (atomic_load(&t->stopping))
        break;
      if (fd == -1 || idle)
        return 1;
    }
    if (fds[1].revents & events)
      return 1;
    if (fds[1].revents)
      return -1;
  }
  return -1;
}
static int connect_peer(Transport *t, int64_t deadline) {
  int fd = socket(AF_UNIX, SOCK_STREAM | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
  if (fd < 0)
    return -1;
  if (connect(fd, (const struct sockaddr *)&endpoint, sizeof(endpoint)) == 0)
    return fd;
  if (errno == EINPROGRESS && wait_for(t, fd, POLLOUT, deadline) == 1) {
    int err = 0;
    socklen_t len = sizeof(err);
    if (!getsockopt(fd, SOL_SOCKET, SO_ERROR, &err, &len) && !err)
      return fd;
  }
  close(fd);
  return -1;
}
static bool transfer(Transport *t, int fd, void *data, bool send_data,
                     size_t left, int64_t deadline) {
  char *p = data;
  while (left && !atomic_load(&t->stopping) && millis() < deadline) {
    ssize_t n =
        send_data ? send(fd, p, left, MSG_NOSIGNAL) : recv(fd, p, left, 0);
    if (n > 0) {
      p += n;
      left -= n;
      continue;
    }
    if (n < 0 && errno == EINTR)
      continue;
    if (n < 0 && (errno == EAGAIN || errno == EWOULDBLOCK) &&
        wait_for(t, fd, send_data ? POLLOUT : POLLIN, deadline) == 1)
      continue;
    break;
  }
  return left == 0;
}
static bool exchange(Transport *t, int fd, Packet *p, int64_t deadline) {
  return transfer(t, fd, p->pcm, true, sizeof(p->pcm), deadline) &&
         transfer(t, fd, p->pcm, false, sizeof(p->pcm), deadline);
}
static void *worker(void *arg) {
  Transport *t = arg;
  while (!atomic_load(&t->stopping)) {
    int64_t deadline = millis() + COLD_MS;
    int fd = connect_peer(t, deadline);
    char hello[sizeof(HVS_READY)];
    Packet p;
    if (fd >= 0 && transfer(t, fd, hello, false, sizeof(hello), deadline) &&
        !memcmp(hello, HVS_READY, sizeof(hello))) {
      while (front(&t->requests))
        pop(&t->requests);
      atomic_store(&t->ready, true);
      // HVS uses 256-frame DSP windows. At 240 frames per request the
      // second exchange can still be the first to run the full algorithm.
      unsigned startup_blocks = 2;
      bool first = true;
      uint64_t next = 0;
      while (!atomic_load(&t->stopping)) {
        const Packet *head = front(&t->requests);
        if (!head) {
          if (wait_for(t, fd, 0, millis() + 100) < 0)
            break;
          continue;
        }
        p = *head;
        pop(&t->requests);
        if (!first && next != p.seq)
          break;
        first = false;
        next = p.seq + 1;
        int timeout = startup_blocks ? COLD_MS : HOT_MS;
        if (startup_blocks) --startup_blocks;
        if (!exchange(t, fd, &p, millis() + timeout))
          break;
        push(&t->replies, p.seq, p.pcm);
      }
    }
    atomic_store(&t->ready, false);
    if (fd >= 0)
      close(fd);
    int64_t retry = millis() + RETRY_MS;
    while (wait_for(t, -1, 0, retry) > 0) {
    }
  }
  return NULL;
}
int transport_start(Transport *t) {
  atomic_init(&t->requests.head, 0);
  atomic_init(&t->requests.tail, 0);
  atomic_init(&t->replies.head, 0);
  atomic_init(&t->replies.tail, 0);
  atomic_init(&t->stopping, false);
  atomic_store(&t->ready, false);
  t->wake = eventfd(0, EFD_NONBLOCK | EFD_CLOEXEC);
  if (t->wake < 0)
    return -errno;
  int rc = pthread_create(&t->thread, NULL, worker, t);
  if (rc) {
    close(t->wake);
    return -rc;
  }
  t->started = true;
  return 0;
}
void transport_request_stop(Transport *t) {
  if (t->started) {
    atomic_store(&t->stopping, true);
    wake_worker(t);
  }
}
void transport_stop(Transport *t) {
  if (!t->started)
    return;
  transport_request_stop(t);
  pthread_join(t->thread, NULL);
  close(t->wake);
  t->started = false;
}