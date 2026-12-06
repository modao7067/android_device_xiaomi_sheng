// SPDX-License-Identifier: Apache-2.0
#include "pcm_stream.h"
#include "headphones/headphones.h"
#include <errno.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>

struct sheng_spatial_pcm_stream {
    sheng_speaker_pcm *speaker;
    sheng_hp_pcm *headphones;
    unsigned width;
    size_t cursor, pending;
    int ended, error;
    float output[SPK_OUTPUT];
    float input[];
};

static sheng_spatial_pcm_stream *allocate_stream(uint32_t input_mask) {
    unsigned width = __builtin_popcount(input_mask);
    sheng_spatial_pcm_stream *s = calloc(1, sizeof(*s) + SPK_FRAMES * width * sizeof(float));
    if (s) s->width = width;
    return s;
}

int sheng_spatial_pcm_stream_open(sheng_spatial_pcm_stream **slot, const char *assets,
        unsigned rate, uint32_t input_mask, uint32_t output_mask, unsigned cap,
        unsigned volume_index, float volume_db, unsigned bank) {
    if (!slot || *slot) return -EINVAL;
    sheng_spatial_pcm_stream *s = allocate_stream(input_mask);
    if (!s) return -ENOMEM;
    int rc = sheng_speaker_pcm_open(&s->speaker, assets, rate, input_mask, output_mask,
            cap, volume_index, volume_db, bank);
    if (rc) { free(s); return rc; }
    *slot = s;
    return 0;
}

int sheng_spatial_pcm_headphones_open(sheng_spatial_pcm_stream **slot, const char *assets,
        uint32_t device, unsigned rate, uint32_t input_mask, uint32_t output_mask, unsigned cap) {
    if (!slot || *slot) return -EINVAL;
    sheng_spatial_pcm_stream *s = allocate_stream(input_mask);
    if (!s) return -ENOMEM;
    int rc = sheng_hp_open(&s->headphones, assets, device, rate, input_mask, output_mask, cap);
    if (rc) { free(s); return rc; }
    *slot = s;
    return 0;
}

static int process_block(sheng_spatial_pcm_stream *s, float *dst) {
    size_t samples = SPK_FRAMES * s->width;
    if (s->headphones) return sheng_hp_process(s->headphones, s->input, samples, dst, SPK_OUTPUT);
    return sheng_speaker_pcm_process(s->speaker, s->input, samples, dst, SPK_OUTPUT);
}

int sheng_spatial_pcm_stream_process(sheng_spatial_pcm_stream *s, const float *input,
        size_t frames, float *output, size_t capacity) {
    if (!s || frames > capacity || frames > SIZE_MAX / sizeof(float) / s->width ||
            (frames && (!input || !output))) return -EINVAL;
    if (s->error) return s->error;
    if (s->ended) return -EPIPE;
    // Check the entire callback before modifying history, including its partial last block.
    for (size_t i = 0; i < frames * s->width; ++i) if (!isfinite(input[i])) return -EINVAL;
    while (frames) {
        size_t count = SPK_FRAMES - s->cursor;
        if (count > frames) count = frames;
        memcpy(s->input + s->cursor * s->width, input, count * s->width * sizeof(float));
        memcpy(output, s->output + s->cursor * 2, count * 2 * sizeof(float));
        input += count * s->width;
        output += count * 2;
        frames -= count;
        s->cursor += count;
        s->pending = SPK_FRAMES;
        if (s->cursor == SPK_FRAMES) {
            s->error = process_block(s, s->output);
            if (s->error) return s->error;
            s->cursor = 0;
        }
    }
    return 0;
}

int sheng_spatial_pcm_stream_drain(sheng_spatial_pcm_stream *s, float *output,
        size_t capacity, size_t *written) {
    if (!written) return -EINVAL;
    *written = 0;
    if (!s || (capacity && !output)) return -EINVAL;
    if (s->error) return s->error;
    if (!s->ended && s->cursor) {
        size_t valid = s->cursor * s->width;
        memset(s->input + valid, 0, (SPK_FRAMES * s->width - valid) * sizeof(float));
        // Retain the preceding block's unconsumed suffix. Reuse the input for
        // the last block, whose valid prefix goes after that suffix in the ring.
        s->error = process_block(s, s->input);
        if (s->error) return s->error;
        memcpy(s->output, s->input, s->cursor * 2 * sizeof(float));
    }
    s->ended = 1;
    while (capacity && s->pending) {
        size_t count = SPK_FRAMES - s->cursor;
        if (count > capacity) count = capacity;
        if (count > s->pending) count = s->pending;
        memcpy(output, s->output + s->cursor * 2, count * 2 * sizeof(float));
        s->cursor = (s->cursor + count) % SPK_FRAMES;
        output += count * 2;
        *written += count;
        capacity -= count;
        s->pending -= count;
    }
    return 0;
}

int sheng_spatial_pcm_stream_close(sheng_spatial_pcm_stream **slot) {
    if (!slot) return -EINVAL;
    if (!*slot) return 0;
    int rc = (*slot)->headphones ? sheng_hp_close(&(*slot)->headphones)
                                : sheng_speaker_pcm_close(&(*slot)->speaker);
    free(*slot);
    *slot = NULL;
    return rc;
}
