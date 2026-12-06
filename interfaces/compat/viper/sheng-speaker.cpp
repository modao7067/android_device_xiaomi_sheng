// SPDX-License-Identifier: Apache-2.0
// sheng session-0 entry point for the stereo speaker profile of ViPERFX_RE.
#include <cerrno>
#include <cstring>
#include "ViperContext.h"

namespace {
constexpr size_t maxFrames = 4096;
constexpr effect_uuid_t implementation = {0x90380da3, 0x8536, 0x4744, 0xa6a3,
                                         {0x57, 0x31, 0x97, 0x0e, 0x64, 0x0f}};
const effect_descriptor_t descriptor = {
    .type = *EFFECT_UUID_NULL, .uuid = implementation, .apiVersion = EFFECT_CONTROL_API_VERSION,
    .flags = EFFECT_FLAG_INSERT_LAST | EFFECT_FLAG_TYPE_INSERT,
    .name = "ViPERFX RE (sheng speaker)", .implementor = "AndroidAudioMods / sheng"
};
struct Instance {
    const effect_interface_s *ops;
    ViperContext dsp;
    bool configured = false;
    int correction = 0;
};
struct Scalar { int32_t status; uint32_t psize, vsize; int32_t id, value; };
static_assert(sizeof(Scalar) == sizeof(effect_param_t) + 8);

int32_t process(effect_handle_t h, audio_buffer_t *in, audio_buffer_t *out) {
    if (!h || !in || !out || !in->raw || !out->raw || !in->frameCount ||
        in->frameCount != out->frameCount || in->frameCount > maxFrames) return -EINVAL;
    auto *instance = reinterpret_cast<Instance *>(h);
    if (!instance->configured) return -ENODATA;
    return instance->dsp.process(in, out);
}

bool validStream(const buffer_config_t& stream) {
    constexpr auto required = EFFECT_CONFIG_SMP_RATE | EFFECT_CONFIG_CHANNELS |
                              EFFECT_CONFIG_FORMAT | EFFECT_CONFIG_ACC_MODE;
    return (stream.mask & required) == required && stream.samplingRate == 48000 &&
           stream.channels == AUDIO_CHANNEL_OUT_STEREO && stream.buffer.frameCount <= maxFrames &&
           (stream.format == AUDIO_FORMAT_PCM_FLOAT || stream.format == AUDIO_FORMAT_PCM_16_BIT);
}

int32_t command(effect_handle_t h, uint32_t code, uint32_t size, void *data,
                uint32_t *capacity, void *reply) {
    if (!h) return -EINVAL;
    auto *instance = reinterpret_cast<Instance *>(h);
    if (code == EFFECT_CMD_RESET) {
        int32_t status;
        uint32_t n = sizeof(status);
        return instance->dsp.handleCommand(code, 0, nullptr, &n, &status);
    }
    if (!capacity || !reply) return -EINVAL;
    if (code == EFFECT_CMD_SET_CONFIG) {
        if (!data || size != sizeof(effect_config_t) || *capacity != sizeof(int32_t)) return -EINVAL;
        auto cfg = *static_cast<const effect_config_t *>(data);
        if (!validStream(cfg.inputCfg) || !validStream(cfg.outputCfg) ||
            cfg.inputCfg.accessMode != EFFECT_BUFFER_ACCESS_READ ||
            (cfg.outputCfg.accessMode != EFFECT_BUFFER_ACCESS_WRITE && cfg.outputCfg.accessMode != EFFECT_BUFFER_ACCESS_ACCUMULATE) ||
            cfg.inputCfg.buffer.frameCount != cfg.outputCfg.buffer.frameCount) return -EINVAL;
        int rc = instance->dsp.handleCommand(code, size, &cfg, capacity, reply);
        if (!rc && !*static_cast<int32_t *>(reply)) instance->configured = true;
        return rc;
    }
    if (code == EFFECT_CMD_SET_PARAM || code == EFFECT_CMD_GET_PARAM) {
        const bool set = code == EFFECT_CMD_SET_PARAM;
        const size_t bytes = set ? sizeof(Scalar) : offsetof(Scalar, value);
        if (!data || size < bytes || *capacity < (set ? sizeof(int32_t) : sizeof(Scalar))) return -EINVAL;
        Scalar param{};
        memcpy(&param, data, bytes);
        if (param.psize != 4 || param.vsize != 4 || param.id != PARAM_SPEAKER_OPTIMIZATION) return -EINVAL;
        if (!set) {
            param.status = 0;
            param.value = instance->correction;
            memcpy(reply, &param, sizeof(param));
            *capacity = sizeof(param);
            return 0;
        }
        if (param.value != 0 && param.value != 1) return -EINVAL;
        *capacity = sizeof(int32_t);
        int rc = instance->dsp.handleCommand(code, sizeof(param), &param, capacity, reply);
        if (!rc && !*static_cast<int32_t *>(reply)) instance->correction = param.value;
        return rc;
    }
    switch (code) {
        case EFFECT_CMD_ENABLE:
            if (!instance->configured) return -EINVAL;
            [[fallthrough]];
        case EFFECT_CMD_INIT:
        case EFFECT_CMD_DISABLE:
        case EFFECT_CMD_GET_CONFIG:
            return instance->dsp.handleCommand(code, size, data, capacity, reply);
        default: return -EINVAL;
    }
}
int32_t describe(effect_handle_t h, effect_descriptor_t *out) {
    if (!h || !out) return -EINVAL;
    *out = descriptor;
    return 0;
}
const effect_interface_s ops = { .process = process, .command = command, .get_descriptor = describe };
int32_t lookup(const effect_uuid_t *id, effect_descriptor_t *out) {
    if (!id || !out) return -EINVAL;
    if (memcmp(id, &implementation, sizeof(*id))) return -ENOENT;
    *out = descriptor;
    return 0;
}
int32_t create(const effect_uuid_t *id, int32_t, int32_t, effect_handle_t *out) {
    effect_descriptor_t found;
    if (!out) return -EINVAL;
    int rc = lookup(id, &found);
    if (rc) return rc;
    auto *instance = new Instance{&ops};
    *out = reinterpret_cast<effect_handle_t>(instance);
    return 0;
}
int32_t release(effect_handle_t h) {
    if (!h) return -EINVAL;
    delete reinterpret_cast<Instance *>(h);
    return 0;
}
} // namespace
extern "C" {
__attribute__((visibility("default"))) audio_effect_library_t AUDIO_EFFECT_LIBRARY_INFO_SYM = {
    .tag = AUDIO_EFFECT_LIBRARY_TAG, .version = EFFECT_LIBRARY_API_VERSION,
    .name = "ViPERFX RE (sheng speaker)", .implementor = "AndroidAudioMods / sheng",
    .create_effect = create, .release_effect = release, .get_descriptor = lookup,
};
}
