// SPDX-License-Identifier: Apache-2.0
#pragma once
#include "speaker_pcm.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct sheng_spatial_pcm_stream sheng_spatial_pcm_stream;
// Per-session, serialized calls. A successful open adds 480 frames of buffering.
int sheng_spatial_pcm_stream_open(sheng_spatial_pcm_stream **slot, const char *assets,
        unsigned rate, uint32_t input_mask, uint32_t output_mask, unsigned cap,
        unsigned volume_index, float volume_db, unsigned bank);
// Opt-in Bluetooth music endpoint, supplied as a native Android output device.
int sheng_spatial_pcm_headphones_open(sheng_spatial_pcm_stream **slot, const char *assets,
        uint32_t device, unsigned rate, uint32_t input_mask, uint32_t output_mask, unsigned cap);
// Input and output are interleaved float PCM. Capacity and length count frames.
// Supports separate buffers or identical start addresses. Invalid arguments leave
// state unchanged. A backend error is terminal and may leave a partial output.
int sheng_spatial_pcm_stream_process(sheng_spatial_pcm_stream *s, const float *input,
        size_t frames, float *output, size_t capacity);
// End input and emit the buffered stereo frames. Repeat until *written is zero.
int sheng_spatial_pcm_stream_drain(sheng_spatial_pcm_stream *s, float *output,
        size_t capacity, size_t *written);
int sheng_spatial_pcm_stream_close(sheng_spatial_pcm_stream **slot);

#ifdef __cplusplus
}
#endif
