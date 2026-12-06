#pragma once
#include <stddef.h>
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif

typedef struct sheng_hp_pcm sheng_hp_pcm;
// Static c17 Bluetooth headphone music session. Set *slot to NULL before open.
// route uses native audio_devices_t, masks use native positional channel bits.
int sheng_hp_open(sheng_hp_pcm **slot, const char *asset_dir, uint32_t route,
                  unsigned rate, uint32_t in_mask, uint32_t out_mask,
                  unsigned cap);
// One 480-frame interleaved float block. Sizes are in float samples.
int sheng_hp_process(sheng_hp_pcm *pcm, const float *input, size_t samples,
                     float *output, size_t capacity);
int sheng_hp_close(sheng_hp_pcm **slot);
#ifdef __cplusplus
}
#endif
