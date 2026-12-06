#pragma once

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

enum {
    SHENG_SPAT_FRAMES = 480,
    SHENG_SPAT_INPUT_SAMPLES = 6 * SHENG_SPAT_FRAMES,
    SHENG_SPAT_OUTPUT_SAMPLES = 2 * SHENG_SPAT_FRAMES,
    SHENG_SPAT_HP_BYTES = 56280,
    SHENG_SPAT_ROOM_BYTES = 429420,
};

typedef struct sheng_spat sheng_spat;
// Start with *slot == NULL. Pass full verified ODM assets or (NULL, 0) for
// either optional asset. Copies are retained through close. Serialize calls.
int sheng_spat_open(sheng_spat **slot, const void *hp, size_t hp_bytes,
                    const void *room, size_t room_bytes);
// One interleaved S32LE block. Lengths count samples. Output may alias input.
// On failure output is untouched. Reopen after an algorithm error.
int sheng_spat_process(sheng_spat *s, const int32_t *input, size_t input_samples,
                       int32_t *output, size_t output_capacity);
// Clears the slot. A second close succeeds.
int sheng_spat_close(sheng_spat **slot);

#ifdef __cplusplus
}
#endif
