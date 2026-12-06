// SPDX-License-Identifier: Apache-2.0
// Mirror Spatializer::create's output-stage discovery. Never enable an effect.
#include <android/hardware/audio/effect/7.0/IEffectsFactory.h>
#include <cstdio>
#include <cstring>
#include <system/audio_effects/effect_spatializer.h>

namespace E = android::hardware::audio::effect::V7_0;
using android::hardware::hidl_vec;
using android::hardware::audio::common::V7_0::Uuid;

static void printUuid(const Uuid &u) {
  printf("%08x-%04x-%04x-%04x-", u.timeLow, u.timeMid, u.versionAndTimeHigh,
         u.variantAndClockSeqHigh);
  for (unsigned i = 0; i < 6; ++i)
    printf("%02x", u.node[i]);
}

static bool get(E::IEffect &effect, uint32_t key, unsigned width, bool vector) {
  hidl_vec<uint8_t> param;
  param.resize(sizeof(key));
  memcpy(param.data(), &key, sizeof(key));
  const uint32_t bytes = (vector ? 11 : 1) * width;
  bool valid = false;
  auto transaction =
      effect.getParameter(param, bytes, [&](auto status, const auto &value) {
        printf("param=%u status=%d length=%zu bytes=", key,
               static_cast<int>(status), value.size());
        for (auto v : value)
          printf("%02x", v);
        puts("");
        if (status != E::Result::OK || value.size() < width ||
            value.size() > bytes)
          return;
        uint32_t count = 0;
        memcpy(&count, value.data(), width);
        valid = vector ? count <= 10 && value.size() == (count + 1) * width
                       : value.size() == width;
      });
  return transaction.isOk() && valid;
}

int main() {
  const Uuid spatial{
      0xccd4cf09, 0xa79d, 0x46c2, 0x9aae,
      std::array<uint8_t, 6>{0x06, 0xa1, 0x69, 0x8d, 0x6c, 0x8f}};
  auto factory = E::IEffectsFactory::tryGetService();
  if (!factory) {
    fputs("factory unavailable\n", stderr);
    return 1;
  }
  size_t matched = 0;
  bool ok = true;
  auto enumerated = factory->getAllDescriptors([&](auto status,
                                                   const auto &descriptors) {
    if (status != E::Result::OK) {
      ok = false;
      return;
    }
    for (const auto &d : descriptors) {
      if (d.type != spatial)
        continue;
      printf("spatializer[%zu]=", matched++);
      printUuid(d.uuid);
      puts("");
      android::sp<E::IEffect> effect;
      auto created = factory->createEffect(
          d.uuid, AUDIO_SESSION_OUTPUT_STAGE, AUDIO_IO_HANDLE_NONE,
          AUDIO_PORT_HANDLE_NONE, [&](auto rc, const auto &e, uint64_t id) {
            printf("create=%d id=%llu\n", static_cast<int>(rc),
                   (unsigned long long)id);
            if (rc == E::Result::OK)
              effect = e;
          });
      if (!created.isOk() || !effect) {
        ok = false;
        continue;
      }
      ok &= get(*effect, SPATIALIZER_PARAM_HEADTRACKING_SUPPORTED, 1, false);
      ok &= get(*effect, SPATIALIZER_PARAM_SUPPORTED_LEVELS, 1, true);
      ok &= get(*effect, SPATIALIZER_PARAM_SUPPORTED_SPATIALIZATION_MODES, 1,
                true);
      ok &= get(*effect, SPATIALIZER_PARAM_SUPPORTED_CHANNEL_MASKS, 4, true);
      bool outputMasks =
          get(*effect, SPATIALIZER_PARAM_SPATIALIZED_CHANNEL_MASKS, 4, true);
      printf("optional_spatialized_masks=%d\n", outputMasks);
      auto closed = effect->close();
      ok &= closed.isOk() && static_cast<E::Result>(closed) == E::Result::OK;
    }
  });
  return enumerated.isOk() && matched && ok ? 0 : 1;
}
