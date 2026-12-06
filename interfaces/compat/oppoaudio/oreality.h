#pragma once
#include <stddef.h>
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
enum {
  SHENG_OREALITY_FRAMES = 480,
  SHENG_OREALITY_SAMPLES = 960,
  SHENG_OREALITY_HP_BYTES = 56280,
  SHENG_OREALITY_ROOM_BYTES = 429420
};
typedef struct sheng_oreality sheng_oreality;
int sheng_oreality_open(sheng_oreality **slot, const void *hp, size_t hp_bytes,
                        const void *room, size_t room_bytes);
int sheng_oreality_process(sheng_oreality *s, const int32_t *input,
                           size_t input_samples, int32_t *output,
                           size_t output_capacity);
int sheng_oreality_close(sheng_oreality **slot);
#ifdef __cplusplus
}
#endif
