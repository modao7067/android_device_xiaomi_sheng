#pragma once
#include "speaker.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct sheng_speaker_pcm sheng_speaker_pcm;
// Dedicated stationary Speaker/Music session. All masks are native positional
// output masks. Supported input widths: 2, 6, 8, 12; output must be stereo.
// The caller supplies the cap (2, 4, 6, 8 or 12), OEM index, dB and bank.
int sheng_speaker_pcm_open(sheng_speaker_pcm **slot, const char *asset_dir,
                           unsigned rate, uint32_t input_mask, uint32_t output_mask,
                           unsigned cap, unsigned index, float volume_db, unsigned bank);
// Exactly 480 frames of interleaved float, counts in scalar samples. Supports
// overlapping buffers. Argument errors leave output and filter history intact.
// Samples must be finite. Close the session after an AudioX processing error.
int sheng_speaker_pcm_process(sheng_speaker_pcm *s, const float *input, size_t samples,
                              float *output, size_t capacity);
int sheng_speaker_pcm_close(sheng_speaker_pcm **slot);

#ifdef __cplusplus
}
#endif
