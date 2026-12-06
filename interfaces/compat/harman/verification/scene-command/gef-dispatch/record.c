#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

typedef uint32_t u32;
struct descriptor { const u32 *payload; size_t bytes; };
extern int live_dispatch(const u32 *, struct descriptor *, const u32 *, u32, int);
extern int cache_dispatch(const u32 *, struct descriptor *, const u32 *, u32, int);
static int injected;
static void record(u32 id, const u32 *p, size_t n, u32 dev, u32 stream) {
    assert(n == 28 || n == 32);
    printf("%u %u %u %zu", id, dev, stream, n);
    for (size_t i=0; i<n/4; ++i) printf(" %u", p[i]);
}
int record_live(u32 id, const u32 *p, size_t n, u32 dev, u32 stream, u32 dir) {
    record(id, p, n, dev, stream);
    printf(" %u\n", dir);
    return injected;
}
int record_cache(u32 id, const u32 *p, size_t n, u32 dev, u32 stream, u32 rate,
                 u32 instance, u32 dir, unsigned char playback) {
    record(id, p, n, dev, stream);
    printf(" %u %u %u %u\n", rate, instance, dir, playback);
    return injected;
}
int main(int argc, char **argv) {
    // Input contains one captured MiSound config (4 words), then its payload.
    assert(argc == 6);
    const int cache = atoi(argv[1]);
    u32 dev = atoi(argv[2]), stream = atoi(argv[3]);
    int count = atoi(argv[4]);
    assert(count <= 1);
    injected = atoi(argv[5]);
    u32 config[4], payload[8];
    size_t words = cache ? 7 : 8;
    assert(fread(config, sizeof(u32), 4, stdin) == 4);
    assert(fread(payload, sizeof(u32), words, stdin) == words && getchar() == EOF);
    struct descriptor desc = {payload, words*4};
    int rc = (cache ? cache_dispatch : live_dispatch)(config, &desc, &dev, stream, count);
    printf("rc %d\n", rc);
}
