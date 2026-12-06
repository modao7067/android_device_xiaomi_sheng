// SPDX-License-Identifier: Apache-2.0
#include "dry.h"
#include <audio_utils/ChannelMix.h>
#include <errno.h>
#include <string.h>

// These are the same precompiled stereo fold kernels as AOSP EffectDownmix.
// They read the whole input frame before writing its two output samples.
template <audio_channel_mask_t Mask>
static void fold(const float *src, float *dst, size_t frames, bool add) {
  using android::audio_utils::channels::sparseChannelMatrixMultiply;
  if (add)
    sparseChannelMatrixMultiply<Mask, AUDIO_CHANNEL_OUT_STEREO, true>(src, dst,
                                                                      frames);
  else
    sparseChannelMatrixMultiply<Mask, AUDIO_CHANNEL_OUT_STEREO, false>(src, dst,
                                                                       frames);
}

int sheng_render_dry(uint32_t mask, const float *src, float *dst, size_t frames,
                     bool add) {
  switch (mask) {
  case AUDIO_CHANNEL_OUT_STEREO:
    if (add) {
      for (size_t i = 0; i < 2 * frames; ++i)
        dst[i] += src[i];
    } else if (dst != src) {
      memcpy(dst, src, frames * 2 * sizeof(float));
    }
    break;
  case AUDIO_CHANNEL_OUT_5POINT1:
    fold<AUDIO_CHANNEL_OUT_5POINT1>(src, dst, frames, add);
    break;
  case AUDIO_CHANNEL_OUT_7POINT1:
    fold<AUDIO_CHANNEL_OUT_7POINT1>(src, dst, frames, add);
    break;
  case AUDIO_CHANNEL_OUT_7POINT1POINT4:
    fold<AUDIO_CHANNEL_OUT_7POINT1POINT4>(src, dst, frames, add);
    break;
  default:
    return -EINVAL;
  }
  return 0;
}
