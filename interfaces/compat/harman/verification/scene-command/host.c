/* Single-threaded host for the pinned sheng AArch64 methods in stock.S. */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef uint32_t u32;
struct values { u32 key, tag, pid, tkv, size; void *data; };
struct pair { u32 id; struct values *value; };
struct vector { void *unused; struct pair *pairs; size_t count; };
struct descriptor { const u32 *words; u32 size; };
struct config { u32 flags, device, rate, persist; };
struct buffer { char pad[24]; void *data; size_t capacity, offset; };
struct message { int what; struct buffer *buffer; };
static _Alignas(16) unsigned char driver[4608], effect[4800];
void *driver_ptr = driver;
static struct message *pending;
static int worker_rc, live_rc, store_rc;
extern int command(void *, u32, u32, void *, u32 *, int *);
extern void init_cache(void *);
extern int set_device(void *, u32);
extern int apply_param(void *, u32, const int *, int, int);
extern void receive_message(void *, struct message **);

int ignored(void) { return 0; }
void *allocate(size_t size) { return calloc(1, size); }
int route_refresh(void) { return 0; } /* No graph/control replay on route change. */
long vector_add(struct vector *v, const struct pair *p) {
    v->pairs = realloc(v->pairs, (v->count + 1) * sizeof(*p));
    assert(v->pairs);
    v->pairs[v->count] = *p;
    return (long)v->count++;
}
long vector_find(const struct vector *v, const u32 *id) {
    for (size_t i = 0; i < v->count; i++)
        if (v->pairs[i].id == *id) return (long)i;
    return -1;
}
int set_property(const char *key, const char *value) {
    printf("property %s %s\n", key, value);
    return 0;
}
void init_buffer(struct buffer *b, size_t n) {
    b->data = calloc(1, n);
    b->capacity = n;
}
void buffer_range(struct buffer *b, size_t start, size_t size) {
    assert(start + size <= b->capacity);
    b->offset = start;
}
void init_message(struct message *m, int what) { m->what = what; }
void set_buffer(struct message *m, const char *key, struct buffer **b) {
    assert(!strcmp(key, "buffer"));
    m->buffer = *b;
}
void post_message(struct message *m) { assert(!pending); pending = m; }
int message_what(struct message *m) { return m->what; }
int find_buffer(struct message *m, const char *key, struct buffer **b) {
    assert(!strcmp(key, "buffer"));
    *b = m->buffer;
    return 1;
}
int observe_worker(void *self, u32 id, const int *value, int size, int update) {
    assert(self == driver && id == 15 && size == 4 && update == 1);
    worker_rc = apply_param(self, id, value, size, update);
    return worker_rc;
}
static int capture(const char *op, int rc, const struct config *c, const struct descriptor *d) {
    assert(d->size == 28 || d->size == 32);
    printf("%s %u %u %u %u %d", op, c->device, c->flags, c->rate, c->persist, rc);
    for (size_t i = 0; i < d->size / 4; i++) printf(" %u", d->words[i]);
    puts("");
    return rc;
}
extern u32 pal_stream_type(u32 flags);
extern int session_tkv(void *session, void *stream, const u32 *payload);
unsigned char log_mask;
struct kv_vector { uint64_t *begin, *end, *capacity; };
struct append_args { uint64_t **out; uint64_t *pair; struct kv_vector *vec; };
void vector_append_one(struct append_args *args) {
    // Only the single-element case used by MiSound scenario TKV is in scope.
    struct kv_vector *v = args->vec;
    assert(!v->begin);
    v->begin = malloc(sizeof(*v->begin));
    *v->begin = *args->pair;
    *args->out = v->end = v->capacity = v->begin + 1;
}
static void *control(void *self, const char *name, int *frontend, int direction) {
    assert(self && frontend && !strcmp(name, "setParamTag"));
    assert(direction == 1 || direction == 2);
    return (void *)(uintptr_t)direction;
}
int mixer_write(void *ctl, const u32 *data, size_t len) {
    assert(len == 16);
    printf("mixer %u %u %u %u %u\n", (unsigned)(uintptr_t)ctl,
           data[0], data[1], data[2], data[3]);
    return live_rc;
}
static int session_switch(void *session) { assert(session == driver); return 0; }
static int live(void *session, const struct config *c, const struct descriptor *d) {
    assert(session == driver);
    u32 type = pal_stream_type(c->flags);
    printf("stream %u %u\n", c->flags, type);
    // Supply one matched deep-buffer session. Other streams have injected GEF status.
    int rc = live_rc;
    if (type == 2) {
        void *vtable[31] = { [30] = control };
        void **pal_session = vtable;
        assert(d->size == 32 && d->words[1] == 1);
        rc = session_tkv(&pal_session, NULL, d->words + 1);
    }
    return capture("live", rc, c, d);
}
static int store(void *session, const struct config *c, const struct descriptor *d) {
    assert(session == driver);
    return capture("store", store_rc, c, d);
}
static void send_scene(int value, u32 route_after_post) {
    u32 param[] = {0, 4, 4, 15, value}, reply_size = 4;
    int reply = -1;
    worker_rc = 12345;
    printf("send %d\n", value);
    int rc = command(effect, 5, sizeof(param), param, &reply_size, &reply);
    assert(pending && pending->what == 2);
    printf("queued %d %d\n", rc, reply);
    if (route_after_post) {
        assert(set_device(driver, route_after_post) == 0);
        assert(*(u32 *)driver == route_after_post);
    }
    receive_message(NULL, &pending);
    printf("worker %d\n", worker_rc);
    free(pending->buffer->data);
    free(pending->buffer);
    free(pending);
    pending = NULL;
}
int main(int argc, char **argv) {
    assert(argc == 5 || argc == 6);
    u32 route = strtoul(argv[1], NULL, 0);
    int automatic_scene = atoi(argv[2]);
    live_rc = atoi(argv[3]);
    store_rc = atoi(argv[4]);
    // Fixture for an already registered GEF session and the no-rate-entry fallback.
    memcpy(effect + 4696, &driver_ptr, sizeof(driver_ptr));
    memcpy(driver + 8, &driver_ptr, sizeof(driver_ptr));
    *(u32 *)(driver + 192) = 48000;
    *(int *)(driver + 20) = automatic_scene;
    *(int (**)(void *, const struct config *, const struct descriptor *))(driver + 80) = live;
    *(int (**)(void *, const struct config *, const struct descriptor *))(driver + 96) = store;
    init_cache(driver);
    assert(set_device(driver, route) == 0 && *(u32 *)driver == route);
    if (argc == 6 && strcmp(argv[5], "power") == 0) {
        assert(route == 2);
        *(int (**)(void *))(driver + 48) = session_switch;
        *(int (**)(void *))(driver + 56) = session_switch;
        // Begin disabled, then exercise public ENABLE, DISABLE and ENABLE again.
        const u32 commands[] = {3, 4, 3};
        for (size_t i = 0; i < sizeof(commands)/sizeof(commands[0]); i++) {
            int reply = -1;
            u32 reply_size = sizeof(reply);
            printf("power %u\n", commands[i]);
            assert(command(effect, commands[i], 0, NULL, &reply_size, &reply) == 0 && reply == 0);
            assert(driver[16] == (commands[i] == 3));
        }
        return 0;
    }
    send_scene(6, argc == 6 ? strtoul(argv[5], NULL, 0) : 0);
    send_scene(6, 0);
    send_scene(4, 0);
    return 0;
}
