/* SPDX-License-Identifier: Apache-2.0 */
#pragma once
#ifdef __cplusplus
extern "C" {
#endif

enum { SHENG_HISTEN_BLOCK = 240, SHENG_HISTEN_CHANNELS = 2 };
struct sheng_histen_direct;
/* Single-owner instance. 48 kHz, stereo interleaved float, 240 frames per call.
 * open and close run outside the mix callback. Nonzero means discard output. */
int sheng_histen_direct_open(struct sheng_histen_direct **out);
int sheng_histen_direct_process(struct sheng_histen_direct *instance, const float *in, float *out);
void sheng_histen_direct_close(struct sheng_histen_direct *instance);
#ifdef __cplusplus
}
#endif
