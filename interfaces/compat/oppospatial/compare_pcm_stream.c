// SPDX-License-Identifier: Apache-2.0
#include "pcm_stream.h"
#include <errno.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define REQUIRE(expr) do { if (!(expr)) { fprintf(stderr, "line %d: %s\n", __LINE__, #expr); exit(1); } } while (0)
enum { MAX_WIDTH = 12, MAX_FRAMES = 2141 };
static float source[MAX_FRAMES * MAX_WIDTH];
static float reference[(MAX_FRAMES + SPK_FRAMES) * 2];
static float result[(MAX_FRAMES + SPK_FRAMES) * 2];
static float chunk[MAX_FRAMES * MAX_WIDTH];
static float padded[SPK_FRAMES * MAX_WIDTH], stereo[SPK_OUTPUT];

static void check(const char *assets, uint32_t mask, unsigned cap, size_t frames, int inplace) {
    unsigned width = __builtin_popcount(mask);
    sheng_spatial_pcm_stream *stream = NULL;
    sheng_speaker_pcm *block = NULL;
    const size_t delay = frames ? SPK_FRAMES : 0;
    uint32_t noise = 18241;
    for (size_t i = 0; i < frames * width; ++i) {
        noise = noise * 1664525u + 1013904223u;
        source[i] = ((int)(noise >> 16) - 32768) * 0x1p-17f;
    }
    memset(reference, 0, sizeof(reference));
    REQUIRE(!sheng_speaker_pcm_open(&block, assets, 48000, mask, 3, cap, 8, -12, 0));
    for (size_t f = 0; f < frames; f += SPK_FRAMES) {
        size_t n = frames - f < SPK_FRAMES ? frames - f : SPK_FRAMES;
        memset(padded, 0, SPK_FRAMES * width * sizeof(float));
        memcpy(padded, source + f * width, n * width * sizeof(float));
        REQUIRE(!sheng_speaker_pcm_process(block, padded, SPK_FRAMES * width, stereo, SPK_OUTPUT));
        memcpy(reference + (delay + f) * 2, stereo, n * 2 * sizeof(float));
    }
    REQUIRE(!sheng_speaker_pcm_close(&block));
    REQUIRE(!sheng_spatial_pcm_stream_open(&stream, assets, 48000, mask, 3, cap, 8, -12, 0));
    REQUIRE(!sheng_spatial_pcm_stream_process(stream, NULL, 0, NULL, 0));
    REQUIRE(sheng_spatial_pcm_stream_process(stream, source, SIZE_MAX, result, SIZE_MAX) == -EINVAL);
    static const size_t chunks[] = {1, 479, 3, 1025, 7, 94};
    memset(result, 0x67, sizeof(result));
    size_t pos = 0;
    for (unsigned i = 0; pos < frames; ++i) {
        size_t n = chunks[i % (sizeof(chunks) / sizeof(chunks[0]))];
        if (n > frames - pos) n = frames - pos;
        memcpy(chunk, source + pos * width, n * width * sizeof(float));
        float *out = result + pos * 2;
        REQUIRE(sheng_spatial_pcm_stream_process(stream, chunk, n, out, n - 1) == -EINVAL);
        chunk[n * width - 1] = NAN;
        REQUIRE(sheng_spatial_pcm_stream_process(stream, chunk, n, out, n) == -EINVAL);
        chunk[n * width - 1] = source[(pos + n) * width - 1];
        REQUIRE(!sheng_spatial_pcm_stream_process(stream, chunk, n, inplace ? chunk : out, n));
        if (inplace) memcpy(out, chunk, n * 2 * sizeof(float));
        pos += n;
    }
    size_t n = 1;
    REQUIRE(sheng_spatial_pcm_stream_drain(stream, NULL, 1, &n) == -EINVAL && !n);
    REQUIRE(!sheng_spatial_pcm_stream_drain(stream, NULL, 0, &n) && !n);
    do {
        float tail[2 * 43];
        REQUIRE(!sheng_spatial_pcm_stream_drain(stream, tail, 43, &n));
        REQUIRE(n <= 43 && pos + n <= frames + delay);
        memcpy(result + pos * 2, tail, n * 2 * sizeof(float));
        pos += n;
    } while (n);
    REQUIRE(pos == frames + delay);
    REQUIRE(!memcmp(result, reference, pos * 2 * sizeof(float)));
    REQUIRE(sheng_spatial_pcm_stream_process(stream, NULL, 0, NULL, 0) == -EPIPE);
    REQUIRE(!sheng_spatial_pcm_stream_close(&stream) && !stream);
    REQUIRE(!sheng_spatial_pcm_stream_close(&stream));
}

int main(int argc, char **argv) {
    REQUIRE(argc == 2);
    const uint32_t masks[] = {3, 0x3f, 0x63f, 0x2d63f};
    const unsigned caps[] = {2, 4, 6, 8, 12};
    const size_t lengths[] = {0, 1, 479, 480, 481, 960, MAX_FRAMES};
    for (unsigned m = 0; m < 4; ++m) {
        for (unsigned c = 0; c < 5; ++c) check(argv[1], masks[m], caps[c], MAX_FRAMES, (m + c) % 2);
        for (unsigned i = 0; i < sizeof(lengths) / sizeof(lengths[0]); ++i)
            check(argv[1], masks[m], 4, lengths[i], i % 2);
    }
    puts("PASS: 48 streams matched 480-frame AudioX renders bit for bit, including drain");
    return 0;
}
