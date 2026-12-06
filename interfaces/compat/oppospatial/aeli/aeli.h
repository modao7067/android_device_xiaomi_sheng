// SPDX-License-Identifier: Apache-2.0
#pragma once
#include <hardware/audio_effect.h>

#define SHENG_SPATIAL_UUID                                                     \
  {0xd82572da, 0x6b88, 0x48c9, 0xa2f2, {0x3a, 0x48, 0x61, 0x71, 0x3f, 0x86}}
// sheng parameter key for Spatializer.setEffectParameter(key, byte[16]).
// cap=0 follows track metadata; a nonzero legacy cap asserts the requested maximum.
// Four little-endian 32-bit fields; db uses IEEE 754 binary32.
#define SHENG_SPATIAL_PARAM_TUNING 0x53485001
struct sheng_spatial_tuning {
  uint32_t cap, index;
  float db;
  uint32_t bank;
};
