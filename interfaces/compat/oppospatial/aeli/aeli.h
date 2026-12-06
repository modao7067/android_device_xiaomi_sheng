// SPDX-License-Identifier: Apache-2.0
#pragma once
#include <hardware/audio_effect.h>

#define SHENG_SPATIAL_UUID                                                     \
  {0xd82572da, 0x6b88, 0x48c9, 0xa2f2, {0x3a, 0x48, 0x61, 0x71, 0x3f, 0x86}}
// sheng parameter key for Spatializer.setEffectParameter(key, byte[16]).
// cap=0 follows track metadata; a nonzero legacy cap asserts the requested
// maximum. Four little-endian 32-bit fields; db uses IEEE 754 binary32.
#define SHENG_SPATIAL_PARAM_TUNING 0x53485001
struct sheng_spatial_tuning {
  uint32_t cap, index;
  float db;
  uint32_t bank;
};

#define SHENG_SPATIAL_PARAM_STATUS 0x53485002
#define SHENG_STATUS_ACTIVE 1u
#define SHENG_STATUS_DRAINING 2u
// Version 1 wire layout, little endian. Lifetime counters belong to this
// handle.
struct sheng_spatial_status {
  uint32_t version;
  int32_t io;
  uint64_t instance_id, wet_frames, input_signal_callbacks,
      output_signal_callbacks;
  uint32_t mixer_mask, mixer_width, requested_max, stream_cap;
  uint32_t index;
  float db;
  uint32_t bank, device, flags;
  int32_t last_process_error, last_control_error;
  uint32_t busy_callbacks;
};
_Static_assert(sizeof(struct sheng_spatial_status) == 88, "status wire size");
