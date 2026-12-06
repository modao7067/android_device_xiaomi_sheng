/* SPDX-License-Identifier: Apache-2.0 */
/* Private OHOS LP64 worker. One effect lifetime per music stream. */
#include "protocol.h"
#include <dlfcn.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

struct descriptor { _Alignas(8) unsigned char library[24], effect[24]; };
struct buffer { size_t frames; void *data; };
struct transfer { uint32_t bytes; void *data; };
struct interface;
typedef struct interface **handle;
struct interface {
    int (*process)(handle, struct buffer *, struct buffer *);
    int (*command)(handle, unsigned, struct transfer *, struct transfer *);
};
struct library {
    unsigned version;
    const char *name, *implementor;
    bool (*check)(struct descriptor *);
    int (*create)(struct descriptor *, handle *);
    int (*release)(handle);
};

enum { INIT = 0, ENABLE = 2, SET_PARAM = 4, FRAMES = 240, CHANNELS = 2 };
_Static_assert(sizeof(struct descriptor) == 48 && sizeof(struct buffer) == 16 &&
               sizeof(struct transfer) == 16 && sizeof(float) == 4, "HVS LP64 ABI");

static int configure(handle h, bool wet) {
    int32_t reply = -1;
    struct transfer empty = {0}, res = {sizeof(reply), &reply};
    // Captured command 4 for HVS_HEADPHONE_MUSIC, fixed head pose.
    uint32_t words[24] = {0,4,0,2,1,1,0,65535,0,3,1,wet,1,0,0,0,1};
    struct transfer param = {sizeof(words), words};
    if ((*h)->command(h, INIT, &empty, &res) || (*h)->command(h, ENABLE, &empty, &res))
        return -1;
    reply = 0; // The stock caller supplies a zero-initialized reply word.
    res.bytes = sizeof(reply);
    int rc = (*h)->command(h, SET_PARAM, &param, &res);
    fprintf(stderr, "HVS_HEADPHONE_MUSIC command=4 rc=%d reply=%d\n", rc, reply);
    return rc || res.bytes != sizeof(reply) || reply != (wet ? 21 : 0);
}

static int stream(handle h) {
    float input[FRAMES * CHANNELS], output[FRAMES * CHANNELS];
    for (;;) {
        size_t bytes = 0;
        while (bytes < sizeof(input)) {
            size_t got = fread((char *)input + bytes, 1, sizeof(input) - bytes, stdin);
            bytes += got;
            if (got == 0) {
                if (ferror(stdin) || bytes % (CHANNELS * sizeof(float))) return 1;
                break;
            }
        }
        if (!bytes) return 0;
        /* Keep 240-frame HVS cadence; pad only a final short read and trim it. */
        memset((char *)input + bytes, 0, sizeof(input) - bytes);
        struct buffer in = {FRAMES, input}, out = {FRAMES, output};
        if ((*h)->process(h, &in, &out) || out.data != output || out.frames != FRAMES)
            return 1;
        if (fwrite(output, 1, bytes, stdout) != bytes || fflush(stdout)) return 1;
    }
}

int hvs_assets_open(void);

int main(int argc, char **argv) {
    bool insert = argc == 2 && !strcmp(argv[1], "--insert");
    if (argc != 2 || (!insert && strcmp(argv[1], "a2dp-headphones-music") && strcmp(argv[1], "stock-off"))) {
        fprintf(stderr, "expected a2dp-headphones-music or stock-off\n");
        return 2;
    }
    if (hvs_assets_open()) { fprintf(stderr, "HVS private assets unavailable\n"); return 3; }
    void *dso = dlopen("libaudio_integration_hvs.z.so", RTLD_NOW | RTLD_LOCAL);
    if (!dso) { fprintf(stderr, "HVS load: %s\n", dlerror()); return 3; }
    struct library *lib = dlsym(dso, "AELI");
    struct descriptor desc = {{6,'h','v','s'}, {6,'h','v','s'}};
    handle h = NULL;
    if (!lib || lib->version != 1 || !lib->check(&desc) || lib->create(&desc, &h) || !h) return 4;
    int rc = configure(h, insert || !strcmp(argv[1], "a2dp-headphones-music"));
    if (!rc && insert && (fwrite(HVS_READY, 1, sizeof(HVS_READY), stdout) != sizeof(HVS_READY) || fflush(stdout))) rc = 1;
    if (!rc) rc = stream(h);
    if (lib->release(h)) rc = 1;
    /* The donor probe terminates after release, before OHOS process destructors. */
    _Exit(rc != 0);
}
