// SPDX-License-Identifier: Apache-2.0
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
int sheng_render_dry(uint32_t mask, const float *src, float *dst, size_t frames,
                     bool accumulate);
#ifdef __cplusplus
}
#endif
