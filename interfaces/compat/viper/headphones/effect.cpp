// SPDX-License-Identifier: Apache-2.0
#include <hardware/audio_effect.h>

#include <algorithm>
#include <cerrno>
#include <cstring>
#include <mutex>
#include <new>

#include "ViPER4Android.h"
#include "endpoint.h"
#include "viper/effects/Cure.h"
#include "viper/effects/SoftwareLimiter.h"

namespace {
constexpr effect_uuid_t uuid{
    0x1cb8702a, 0x68e8, 0x4e11, 0x9f0a, {0x5d, 0x0c, 0x08, 0xf9, 0xa5, 0xb7}};
constexpr char name[] = "ViPER Cure headphone crossfeed";
const effect_descriptor_t descriptor{
    .type = *EFFECT_UUID_NULL,
    .uuid = uuid,
    .apiVersion = EFFECT_CONTROL_API_VERSION,
    .flags = EFFECT_FLAG_TYPE_INSERT | EFFECT_FLAG_INSERT_LAST |
             EFFECT_FLAG_DEVICE_IND,
    .name = "ViPER Cure headphone crossfeed",
    .implementor = "AndroidAudioMods / sheng",
};
using namespace cure_endpoint;
constexpr size_t maxFrames = 4096;
// ViPER::DispatchCommand(PARAM_CURE_CROSS_FEED_STRENGTH).
constexpr Crossfeed::Preset presets[] = {{650, 95}, {700, 60}, {700, 45}};
struct State {
  const effect_interface_s* ops;
  Cure cure;
  SoftwareLimiter limiter[2];
  float scratch[2 * maxFrames];
  effect_config_t cfg{};
  uint32_t device = AUDIO_DEVICE_NONE;
  std::mutex lock;
  uint32_t generation = nextGeneration();
  uint64_t address = 0;
  Clock::time_point until{};
  int strength = 2;
  bool configured = false, active = false, crossfeed = false;

  void revoke() {
    generation = nextGeneration();
    address = 0;
    reset();
  }
  void expire() {
    if (address && Clock::now() >= until) revoke();
  }
  int setEvidence(const void* data, uint32_t size) {
    if (size == sizeof(uint32_t)) {
      uint32_t value;
      memcpy(&value, data, sizeof(value));
      revoke();
      return value == 0 ? 0 : -EINVAL;
    }
    expire();
    Evidence e{};
    if (size == sizeof(e)) memcpy(&e, data, size);
    uint64_t next = (uint64_t(e.addressHi24) << 24) | e.addressLo24;
    if (!configured || device != AUDIO_DEVICE_OUT_BLUETOOTH_A2DP ||
        !valid(e, generation) || (address && address != next)) {
      revoke();
      return -EINVAL;
    }
    address = next;
    until = Clock::now() + kLease;
    return 0;
  }
  void reset() {
    cure.Reset();
    for (auto& side : limiter) side.Reset();
  }
};

bool headphone(uint32_t route) {
  return route == AUDIO_DEVICE_OUT_WIRED_HEADSET ||
         route == AUDIO_DEVICE_OUT_WIRED_HEADPHONE ||
         route == AUDIO_DEVICE_OUT_BLUETOOTH_A2DP_HEADPHONES ||
         route == AUDIO_DEVICE_OUT_BLE_HEADSET ||
         route == AUDIO_DEVICE_OUT_USB_HEADSET;
}

int32_t process(effect_handle_t h, audio_buffer_t* in, audio_buffer_t* out) {
  if (!h || !in || !out || !in->raw || !out->raw || !in->frameCount ||
      in->frameCount != out->frameCount || in->frameCount > maxFrames)
    return -EINVAL;
  auto& s = *reinterpret_cast<State*>(h);
  std::lock_guard guard(s.lock);
  s.expire();
  if (!s.configured || !s.active || (!headphone(s.device) && !s.address))
    return -ENODATA;
  const size_t frames = in->frameCount;
  memcpy(s.scratch, in->raw, frames * 2 * sizeof(float));
  s.cure.Process(s.scratch, frames);
  const bool add =
      s.cfg.outputCfg.accessMode == EFFECT_BUFFER_ACCESS_ACCUMULATE;
  for (size_t i = 0; i < frames * 2; ++i) {
    float sample = s.limiter[i % 2].Process(s.scratch[i]);
    out->f32[i] = add ? std::clamp(out->f32[i] + sample, -1.f, 1.f) : sample;
  }
  return 0;
}

bool valid(const buffer_config_t& b) {
  constexpr unsigned required = EFFECT_CONFIG_SMP_RATE |
                                EFFECT_CONFIG_CHANNELS | EFFECT_CONFIG_FORMAT |
                                EFFECT_CONFIG_ACC_MODE;
  return (b.mask & required) == required && b.samplingRate == 48000 &&
         b.channels == AUDIO_CHANNEL_OUT_STEREO &&
         b.format == AUDIO_FORMAT_PCM_FLOAT &&
         (!(b.mask & EFFECT_CONFIG_BUFFER) || b.buffer.frameCount <= maxFrames);
}

struct Scalar {
  int32_t status;
  uint32_t psize, vsize;
  int32_t id, value;
};
static_assert(sizeof(Scalar) == sizeof(effect_param_t) + 8);

int32_t command(effect_handle_t h, uint32_t cmd, uint32_t size, void* data,
                uint32_t* capacity, void* reply) {
  if (!h) return -EINVAL;
  auto& s = *reinterpret_cast<State*>(h);
  std::lock_guard guard(s.lock);
  if (cmd == EFFECT_CMD_RESET) {
    s.revoke();
    return 0;
  }
  if (cmd == EFFECT_CMD_SET_DEVICE) {
    if (!data || size != sizeof(uint32_t)) return -EINVAL;
    uint32_t route;
    memcpy(&route, data, sizeof(route));
    if (route != s.device || route == AUDIO_DEVICE_OUT_BLUETOOTH_A2DP)
      s.revoke();
    s.device = route;
    return 0;
  }
  if (!capacity || !reply) return -EINVAL;
  if (cmd == EFFECT_CMD_GET_CONFIG) {
    if (!s.configured || *capacity < sizeof(s.cfg)) return -EINVAL;
    memcpy(reply, &s.cfg, sizeof(s.cfg));
    *capacity = sizeof(s.cfg);
    return 0;
  }
  if (*capacity < sizeof(int32_t)) return -EINVAL;
  switch (cmd) {
    case EFFECT_CMD_INIT:
      s.active = s.configured = s.crossfeed = false;
      s.device = AUDIO_DEVICE_NONE;
      s.strength = 2;
      s.cure.SetEnable(false);
      s.cure.SetSamplingRate(48000);
      s.cure.SetPreset(presets[s.strength]);
      s.revoke();
      break;
    case EFFECT_CMD_SET_CONFIG: {
      if (!data || size != sizeof(effect_config_t)) return -EINVAL;
      effect_config_t cfg;
      memcpy(&cfg, data, sizeof(cfg));
      if (!valid(cfg.inputCfg) || !valid(cfg.outputCfg) ||
          ((cfg.inputCfg.mask & cfg.outputCfg.mask & EFFECT_CONFIG_BUFFER) &&
           cfg.inputCfg.buffer.frameCount != cfg.outputCfg.buffer.frameCount) ||
          cfg.inputCfg.accessMode != EFFECT_BUFFER_ACCESS_READ ||
          (cfg.outputCfg.accessMode != EFFECT_BUFFER_ACCESS_WRITE &&
           cfg.outputCfg.accessMode != EFFECT_BUFFER_ACCESS_ACCUMULATE))
        return -EINVAL;
      if (s.device == AUDIO_DEVICE_OUT_BLUETOOTH_A2DP) s.revoke();
      s.cfg = cfg;
      s.configured = true;
      break;
    }
    case EFFECT_CMD_ENABLE:
      if (!s.configured) return -EINVAL;
      s.active = true;
      break;
    case EFFECT_CMD_DISABLE:
      s.active = false;
      s.revoke();
      break;
    case EFFECT_CMD_GET_PARAM:
    case EFFECT_CMD_SET_PARAM: {
      bool set = cmd == EFFECT_CMD_SET_PARAM;
      constexpr size_t header = offsetof(Scalar, value);
      if (!data || size < header) return -EINVAL;
      Scalar p{};
      memcpy(&p, data, header);
      if (set && p.id == kEvidence) {
        if (p.psize != 4 || p.vsize != size - header) {
          s.revoke();
          return -EINVAL;
        }
        int rc =
            s.setEvidence(static_cast<const char*>(data) + header, p.vsize);
        memcpy(reply, &rc, sizeof(rc));
        *capacity = sizeof(rc);
        return 0;
      }
      if (p.psize != 4 || p.vsize != 4 ||
          (p.id != PARAM_CURE_CROSS_FEED_ENABLED &&
           p.id != PARAM_CURE_CROSS_FEED_STRENGTH &&
           (set || p.id != kGeneration)))
        return -EINVAL;
      if (set) {
        if (size != sizeof(p)) return -EINVAL;
        memcpy(&p, data, sizeof(p));
      }
      bool toggle = p.id == PARAM_CURE_CROSS_FEED_ENABLED;
      if (!set) {
        if (*capacity < sizeof(p)) return -EINVAL;
        p.status = 0;
        if (p.id == kGeneration) {
          s.expire();
          p.value = s.configured && s.device == AUDIO_DEVICE_OUT_BLUETOOTH_A2DP
                        ? static_cast<int32_t>(s.generation)
                        : 0;
        } else {
          p.value = toggle ? s.crossfeed : s.strength;
        }
        memcpy(reply, &p, sizeof(p));
        *capacity = sizeof(p);
        return 0;
      }
      if (p.value < 0 || p.value > (toggle ? 1 : 2)) return -EINVAL;
      if (toggle) {
        s.crossfeed = p.value != 0;
        s.cure.SetEnable(s.crossfeed);
      } else {
        s.strength = p.value;
        s.cure.SetPreset(presets[p.value]);
      }
      break;
    }
    default:
      return -EINVAL;
  }
  int32_t ok = 0;
  memcpy(reply, &ok, sizeof(ok));
  *capacity = sizeof(ok);
  return 0;
}
int32_t describe(effect_handle_t h, effect_descriptor_t* out) {
  if (!h || !out) return -EINVAL;
  *out = descriptor;
  return 0;
}
const effect_interface_s ops{
    .process = process, .command = command, .get_descriptor = describe};
int32_t lookup(const effect_uuid_t* id, effect_descriptor_t* out) {
  if (!id || !out) return -EINVAL;
  if (memcmp(id, &uuid, sizeof(uuid))) return -ENOENT;
  *out = descriptor;
  return 0;
}
int32_t create(const effect_uuid_t* id, int32_t, int32_t,
               effect_handle_t* out) {
  if (!id || !out) return -EINVAL;
  if (memcmp(id, &uuid, sizeof(uuid))) return -ENOENT;
  auto* s = new (std::nothrow) State{&ops};
  if (!s) return -ENOMEM;
  s->cure.SetSamplingRate(48000);
  *out = reinterpret_cast<effect_handle_t>(s);
  return 0;
}
int32_t release(effect_handle_t h) {
  if (!h) return -EINVAL;
  delete reinterpret_cast<State*>(h);
  return 0;
}
}  // namespace
extern "C" {
__attribute__((visibility(
    "default"))) audio_effect_library_t AUDIO_EFFECT_LIBRARY_INFO_SYM = {
    .tag = AUDIO_EFFECT_LIBRARY_TAG,
    .version = EFFECT_LIBRARY_API_VERSION,
    .name = name,
    .implementor = "AndroidAudioMods / sheng",
    .create_effect = create,
    .release_effect = release,
    .get_descriptor = lookup,
};
}
