#pragma once
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct sheng_speaker_spatial sheng_speaker_spatial;
enum { SPK_FRAMES = 480, SPK_INPUT = 4 * SPK_FRAMES, SPK_OUTPUT = 2 * SPK_FRAMES };

// One music session per caller, 48 kHz. Use a verified ODM etc/spatializer
// directory. Index is the OEM 0..16 volume index. Orientation bank 0 or 1.
// Keep controls constant for the session. Serialize process and close.
int sheng_speaker_open(sheng_speaker_spatial **slot, const char *asset_dir,
                       unsigned index, float volume_db, unsigned bank);
// Legacy raw S32 block, copied in native AudioX buffer order with no transpose.
// Buffers may overlap. Output is written only on success. On a backend error close the session before retrying.
int sheng_speaker_process(sheng_speaker_spatial *s, const int32_t *input, size_t samples,
                          int32_t *output, size_t capacity);
int sheng_speaker_close(sheng_speaker_spatial **slot);

#ifdef __cplusplus
}
#endif
