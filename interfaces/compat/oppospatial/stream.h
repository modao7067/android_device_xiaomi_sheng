#pragma once
#include "speaker.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct sheng_speaker_stream sheng_speaker_stream;
enum { SPK_STREAM_DELAY_FRAMES = SPK_FRAMES };

// Each stream owns a fresh core. Serialize all calls and pass an empty slot.
int sheng_speaker_stream_open(sheng_speaker_stream **slot, const char *asset_dir,
                              unsigned index, float volume_db, unsigned bank);
// Legacy 48 kHz raw S32 stream. A frame counts four input or two output words.
// Blocks retain native core order. For Android float PCM see speaker_pcm.h.
// Capacity is in stereo frames. Buffers must be disjoint or have the same base.
// On success writes exactly frames, initially delayed by SPK_STREAM_DELAY_FRAMES.
// A core failure invalidates the callback output and requires closing the stream.
int sheng_speaker_stream_process(sheng_speaker_stream *s, const int32_t *input,
                                 size_t frames, int32_t *output, size_t capacity);
// End input and read queued output. A nonempty stream yields exactly one latency
// block in total, including any startup silence still due on a very short stream.
// With positive capacity, *written == 0 means exhausted. Zero capacity marks EOS
// without consuming output. Reopen for a new session or close early to discard.
int sheng_speaker_stream_drain(sheng_speaker_stream *s, int32_t *output,
                               size_t capacity, size_t *written);
int sheng_speaker_stream_close(sheng_speaker_stream **slot);

#ifdef __cplusplus
}
#endif
