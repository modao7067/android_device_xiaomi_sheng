/* SPDX-License-Identifier: Apache-2.0 */
#include <dlfcn.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

/* OHOS AELI from the stock AArch64 library. Descriptor strings use its
 * 24-byte short-string representation. The handle owns all DSP state. */
struct descriptor { _Alignas(8) unsigned char library[24], effect[24]; };
struct buffer { unsigned long frames; void *data; };
struct transfer { unsigned size; void *data; };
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
_Static_assert(sizeof(struct descriptor) == 48 && sizeof(struct library) == 48, "AArch64 OHOS ABI required");

static int configure(handle effect, FILE *log) {
    _Alignas(16) unsigned char payload[96];
    FILE *file = fopen("payload.bin", "rb");
    if (!file) return 31;
    bool valid = fread(payload, 1, sizeof(payload), file) == sizeof(payload) &&
                 fgetc(file) == EOF && !ferror(file);
    fclose(file);
    if (!valid) return 31;

    int reply = 0;
    struct transfer request = {0}, response = {sizeof(reply), &reply};
    int init = (*effect)->command(effect, 0, &request, &response);
    if (init) return 24;
    int enable = (*effect)->command(effect, 2, &request, &response);
    fprintf(log, "init=%d enable=%d\n", init, enable);
    if (enable) return 24;
    request = (struct transfer){sizeof(payload), payload};
    reply = -1;
    int rc = (*effect)->command(effect, 4, &request, &response);
    fprintf(log, "command=4 request=%u status=%d reply=%d\n", request.size, rc, reply);
    return rc == 0 && reply == 20 ? 0 : 32;
}

enum { BLOCK = 240, CHANNELS = 2 };
static int process_pcm(handle effect, FILE *input, FILE *output, FILE *log, bool stream) {
    float in[BLOCK * CHANNELS], out[BLOCK * 16];
    unsigned long long frames = 0, blocks = 0;
    struct timespec begin, end;
    if (clock_gettime(CLOCK_MONOTONIC, &begin)) return 46;
    for (;;) {
        size_t bytes = fread(in, 1, sizeof(in), input);
        if (ferror(input)) return 45;
        if (!bytes) break;
        if (bytes % (CHANNELS * sizeof(float)) || (!stream && bytes != sizeof(in))) return 41;
        memset((char *)in + bytes, 0, sizeof(in) - bytes);
        struct buffer src = {BLOCK, in}, dst = {BLOCK, out};
        for (size_t i = 0; i < sizeof(out)/sizeof(*out); ++i) out[i] = 12345.f;
        if ((*effect)->process(effect, &src, &dst)) return 42;
        for (size_t i = 0; i < sizeof(out)/sizeof(*out); ++i) {
            if ((i < BLOCK * CHANNELS) == (out[i] == 12345.f)) return 43;
        }
        if (fwrite(out, 1, bytes, output) != bytes || (stream && fflush(output))) return 44;
        frames += bytes / (CHANNELS * sizeof(float));
        ++blocks;
    }
    if (fflush(output) || clock_gettime(CLOCK_MONOTONIC, &end)) return 45;
    fprintf(log, "process_loop_ns=%lld\n", (end.tv_sec-begin.tv_sec)*1000000000LL + end.tv_nsec-begin.tv_nsec);
    fprintf(log, "blocks=%llu frames=%llu ", blocks, frames);
    return stream || blocks == 2100 ? 0 : 48;
}

int main(int argc, char **argv) {
    bool stream = argc == 2 && !strcmp(argv[1], "--stream");
    if (argc != 1 && !stream) return 2;
    FILE *log = stream ? stderr : stdout;
    FILE *output = NULL;
    if (stream) {
        /* Reserve the original stdout for PCM. Stock diagnostics may use fd 1. */
        int fd = dup(STDOUT_FILENO);
        if (fd < 0 || dup2(STDERR_FILENO, STDOUT_FILENO) < 0) return 40;
        output = fdopen(fd, "wb");
        if (!output) return 40;
    }
    void *module = dlopen("./lib/libaudio_integration_histen.z.so", RTLD_NOW);
    if (!module) { fprintf(log, "%s\n", dlerror()); return 20; }
    struct library *lib = dlsym(module, "AELI");
    if (!lib || lib->version != 1) return 21;
    fprintf(log, "AELI version=%u name=%s implementor=%s\n", lib->version, lib->name, lib->implementor);
    struct descriptor desc = {{12,'h','i','s','t','e','n'}, {12,'h','i','s','t','e','n'}};
    int check = lib->check(&desc);
    fprintf(log, "EffectCheck=%d\n", check);
    if (!check) return 22;
    handle effect = NULL;
    int rc = lib->create(&desc, &effect);
    fprintf(log, "EffectCreate=%d handle=%p\n", rc, (void *)effect);
    if (rc || !effect) return 23;
    rc = configure(effect, log);
    if (!rc) {
        FILE *input = stream ? stdin : fopen("music.f32", "rb");
        if (input && !stream) output = fopen("output.f32", "wb");
        rc = input && output ? process_pcm(effect, input, output, log, stream) : 40;
        if (input && !stream) fclose(input);
    }
    if (output && fclose(output) && !rc) rc = 44;
    int released = lib->release(effect);
    fprintf(log, "release=%d status=%d\n", released, rc);
    fflush(log);
    _Exit(rc ? rc : released != 0);
}
