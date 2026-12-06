// SPDX-License-Identifier: Apache-2.0
#include "../pcm_stream.h"
#include "aeli.h"
#include "dry.h"
#include <errno.h>
#include <math.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>
#include <system/audio_effects/effect_spatializer.h>
#include <unistd.h>

static const effect_descriptor_t descriptor = {
    .type = FX_IID_SPATIALIZER__,
    .uuid = SHENG_SPATIAL_UUID,
    .apiVersion = EFFECT_CONTROL_API_VERSION,
    .flags = EFFECT_FLAG_TYPE_INSERT | EFFECT_FLAG_INSERT_FIRST |
             EFFECT_FLAG_DEVICE_IND,
    .name = "sheng OPPO spatializer",
    .implementor = "sheng",
};
static const uint32_t layouts[] = {
    AUDIO_CHANNEL_OUT_STEREO, AUDIO_CHANNEL_OUT_5POINT1,
    AUDIO_CHANNEL_OUT_7POINT1, AUDIO_CHANNEL_OUT_7POINT1POINT4};

static _Atomic uint32_t instance_sequence;
_Static_assert(ATOMIC_INT_LOCK_FREE == 2,
               "RT contention counter requires lock-free words");
typedef struct {
  struct effect_interface_s *ops;
  pthread_mutex_t lock;
  effect_config_t config;
  struct sheng_spatial_status status;
  struct sheng_spatial_diagnostics diag;
  _Atomic uint32_t busyCallbacks;
  // Format usable on the audio thread while the control thread owns the lock.
  _Atomic uint32_t dryFormat;
  struct sheng_spatial_tuning tuning;
  uint32_t device, trackMax;
  uint8_t level;
  bool configured, tuned, enabled, draining;
  sheng_spatial_pcm_stream *stream;
  float scratch[SPK_OUTPUT];
} Instance;

static bool headphone_device(uint32_t device) {
  return device == AUDIO_DEVICE_OUT_BLUETOOTH_A2DP ||
         device == AUDIO_DEVICE_OUT_BLUETOOTH_A2DP_HEADPHONES ||
         device == AUDIO_DEVICE_OUT_BLE_HEADSET;
}
static bool supported_device(uint32_t device) {
  return device == AUDIO_DEVICE_OUT_SPEAKER || headphone_device(device);
}
static int close_stream(Instance *s) {
  s->draining = false;
  s->status.stream_cap = 0;
  int rc = sheng_spatial_pcm_stream_close(&s->stream);
  return rc > 0 ? -EIO : rc;
}
static unsigned effective_cap(const Instance *s) {
  unsigned width =
      s->configured ? __builtin_popcount(s->config.inputCfg.channels) : 0;
  return width < s->trackMax ? width : s->trackMax;
}
static bool known_cap(unsigned cap) {
  return cap == 2 || cap == 4 || cap == 6 || cap == 8 || cap == 12;
}
static int open_if_ready(Instance *s) {
  unsigned cap = effective_cap(s);
  if (!s->enabled || !s->level || !s->tuned || !known_cap(cap) || s->stream)
    return 0;
  if (!s->configured || !supported_device(s->device))
    return -ENOTSUP;
  if (s->tuning.cap && s->tuning.cap != s->trackMax)
    return 0;
  const char *assets = "/odm/etc/spatializer";
  const uint32_t input = s->config.inputCfg.channels;
  const uint32_t output = s->config.outputCfg.channels;
  int rc;
  if (headphone_device(s->device)) {
    rc = sheng_spatial_pcm_headphones_open(&s->stream, assets, s->device, 48000,
                                          input, output, cap);
  } else {
    rc = sheng_spatial_pcm_stream_open(&s->stream, assets, 48000, input, output,
                                      cap, s->tuning.index, s->tuning.db, s->tuning.bank);
  }
  if (!rc)
    s->status.stream_cap = cap;
  return rc > 0 ? -EIO : rc;
}
static int enable(Instance *s) {
  if (!s->configured || (s->device && !supported_device(s->device)))
    return -ENOTSUP;
  if (!s->enabled) {
    int rc = close_stream(s); // Drop any preceding disable tail.
    if (rc)
      return rc;
    s->enabled = true;
  }
  int rc = open_if_ready(s);
  if (rc)
    s->enabled = false;
  return rc;
}
static int forget_tuning(Instance *s) {
  s->tuned = false;
  return close_stream(s);
}
static bool valid_config(const effect_config_t *cfg) {
  const buffer_config_t *in = &cfg->inputCfg, *out = &cfg->outputCfg;
  unsigned required = EFFECT_CONFIG_CHANNELS | EFFECT_CONFIG_SMP_RATE |
                      EFFECT_CONFIG_FORMAT | EFFECT_CONFIG_ACC_MODE;
  if ((in->mask & required) != required || (out->mask & required) != required ||
      in->format != AUDIO_FORMAT_PCM_FLOAT ||
      out->format != AUDIO_FORMAT_PCM_FLOAT || in->samplingRate != 48000 ||
      out->samplingRate != 48000 || out->channels != AUDIO_CHANNEL_OUT_STEREO ||
      in->accessMode != EFFECT_BUFFER_ACCESS_READ ||
      (out->accessMode != EFFECT_BUFFER_ACCESS_WRITE &&
       out->accessMode != EFFECT_BUFFER_ACCESS_ACCUMULATE))
    return false;
  for (size_t i = 0; i < sizeof(layouts) / sizeof(*layouts); i++) {
    if (layouts[i] == in->channels)
      return true;
  }
  return false;
}
static struct sheng_buffer_fields raw_fields(const buffer_config_t *c) {
  return (struct sheng_buffer_fields){c->channels, c->samplingRate, c->format,
                                      c->accessMode, c->mask};
}
static int configure(Instance *s, const effect_config_t *cfg) {
  s->diag.input = raw_fields(&cfg->inputCfg);
  s->diag.output = raw_fields(&cfg->outputCfg);
  bool valid = valid_config(cfg);
  if (!valid || !s->configured ||
      s->config.inputCfg.channels != cfg->inputCfg.channels) {
    if (s->configured || !valid)
      s->trackMax = 0;
    s->configured = false;
    int rc = forget_tuning(s);
    if (rc)
      return rc;
  }
  if (!valid)
    return -EINVAL;
  s->config = *cfg;
  s->configured = true;
  return 0;
}

// Bound the observation to three frames within the first renderer block of a
// callback.
static bool signal_observed(const float *pcm, size_t frames, unsigned stride,
                            unsigned channels) {
  const size_t positions[] = {0, frames / 2, frames - 1};
  for (unsigned i = 0; i < 3; i++)
    for (unsigned ch = 0; ch < channels; ch++)
      if (pcm[positions[i] * stride + ch] != 0.f)
        return true;
  return false;
}
#define DRY_ADD (1u << 31)

static int validate_buffers(audio_buffer_t *in, audio_buffer_t *out,
                            unsigned width) {
  if (!in || !out || !in->f32 || !out->f32 || !in->frameCount ||
      in->frameCount != out->frameCount)
    return -EINVAL;
  size_t frames = in->frameCount;
  if (frames > SIZE_MAX / sizeof(float) / width)
    return -EINVAL;
  uintptr_t a = (uintptr_t)in->f32, b = (uintptr_t)out->f32;
  if ((a < b && b - a < frames * width * sizeof(float)) ||
      (a > b && a - b < frames * 2 * sizeof(float)))
    return -EINVAL;
  return 0;
}

static int render(Instance *s, audio_buffer_t *in, audio_buffer_t *out) {
  if (!s->configured || (!s->enabled && !s->draining))
    return -ENODATA;
  unsigned width = __builtin_popcount(s->config.inputCfg.channels);
  int valid = validate_buffers(in, out, width);
  if (valid)
    return valid;
  size_t frames = in->frameCount;
  const bool add =
      s->config.outputCfg.accessMode == EFFECT_BUFFER_ACCESS_ACCUMULATE;
  float *dst = out->f32;
  const float *src = in->f32;
  if (s->draining) {
    size_t n = 0;
    int rc = sheng_spatial_pcm_stream_drain(
        s->stream, s->scratch, frames < SPK_FRAMES ? frames : SPK_FRAMES, &n);
    if (rc || !n) {
      s->draining = false;
      return rc ? (rc > 0 ? -EIO : rc) : -ENODATA;
    }
    for (size_t i = 0; i < n * 2; i++)
      dst[i] = add ? dst[i] + s->scratch[i] : s->scratch[i];
    if (!add)
      memset(dst + n * 2, 0, (frames - n) * 2 * sizeof(float));
    return 0;
  }
  if (!s->stream || !s->level)
    return sheng_render_dry(s->config.inputCfg.channels, src, dst, frames, add);
  size_t observedFrames = frames < SPK_FRAMES ? frames : SPK_FRAMES;
  bool inputSignal =
      signal_observed(src, observedFrames, width, s->status.stream_cap);
  bool outputSignal = false;
  if (!add) {
    int rc =
        sheng_spatial_pcm_stream_process(s->stream, src, frames, dst, frames);
    if (rc)
      return rc > 0 ? -EIO : rc;
    outputSignal = signal_observed(dst, observedFrames, 2, 2);
  } else {
    // Validate the entire callback before committing the first scratch chunk.
    if (frames > SPK_FRAMES)
      for (size_t i = 0; i < frames * width; ++i)
        if (!isfinite(src[i]))
          return -EINVAL;
    while (frames) {
      size_t n = frames < SPK_FRAMES ? frames : SPK_FRAMES;
      int rc =
          sheng_spatial_pcm_stream_process(s->stream, src, n, s->scratch, n);
      if (rc)
        return rc > 0 ? -EIO : rc;
      if (frames == in->frameCount)
        outputSignal = signal_observed(s->scratch, n, 2, 2);
      for (size_t i = 0; i < n * 2; i++)
        dst[i] += s->scratch[i];
      frames -= n;
      src += n * width;
      dst += n * 2;
    }
  }
  s->status.wet_frames += in->frameCount;
  s->status.input_signal_callbacks += inputSignal;
  s->status.output_signal_callbacks += outputSignal;
  return 0;
}
static int process(effect_handle_t h, audio_buffer_t *in, audio_buffer_t *out) {
  if (!h)
    return -EINVAL;
  Instance *s = (Instance *)h;
  if (pthread_mutex_trylock(&s->lock)) {
    atomic_fetch_add_explicit(&s->busyCallbacks, 1, memory_order_relaxed);
    uint32_t format = atomic_load_explicit(&s->dryFormat, memory_order_acquire);
    uint32_t mask = format & ~DRY_ADD;
    if (!mask)
      return -ENODATA;
    int rc = validate_buffers(in, out, __builtin_popcount(mask));
    return rc ? rc
              : sheng_render_dry(mask, in->f32, out->f32, in->frameCount,
                                 (format & DRY_ADD) != 0);
  }
  int rc = render(s, in, out);
  if (rc && rc != -ENODATA)
    s->status.last_process_error = rc;
  pthread_mutex_unlock(&s->lock);
  return rc;
}

static int get_param(Instance *s, uint32_t size, const effect_param_t *p,
                     uint32_t *len, effect_param_t *r) {
  const size_t header = sizeof(*p) + sizeof(uint32_t);
  // AudioPolicy sends the key only; the HIDL wrapper may reserve the value
  // area.
  if (!p || size < header || p->psize != 4 ||
      (size != header && size - header != p->vsize) || !len || !r ||
      *len < header)
    return -EINVAL;
  uint32_t key;
  memcpy(&key, p->data, 4);
  const uint8_t levels[] = {2, SPATIALIZATION_LEVEL_NONE,
                            SPATIALIZATION_LEVEL_MULTICHANNEL};
  const uint8_t modes[] = {2, SPATIALIZATION_MODE_TRANSAURAL, SPATIALIZATION_MODE_BINAURAL}, noTracking = 0;
  uint32_t masks[1 + sizeof(layouts) / sizeof(*layouts)];
  const void *v = NULL;
  size_t n = 0;
  const uint8_t activeLevel =
      s->enabled && s->stream ? s->level : SPATIALIZATION_LEVEL_NONE;
  struct sheng_spatial_status state;
  const struct sheng_render_mode mode = {
      1, s->tuned ? SHENG_RENDER_TUNED : SHENG_RENDER_DRY,
      s->status.instance_id};
  switch (key) {
  case SHENG_SPATIAL_PARAM_RENDER_MODE:
    v = &mode;
    n = sizeof(mode);
    break;
  case SHENG_SPATIAL_PARAM_DIAGNOSTICS:
    s->diag.state_flags = (s->configured ? SHENG_DIAG_CONFIGURED : 0) |
                          (s->tuned ? SHENG_DIAG_TUNED : 0) |
                          (s->enabled ? SHENG_DIAG_ENABLE_REQUESTED : 0) |
                          (s->level ? SHENG_DIAG_LEVEL_REQUESTED : 0);
    v = &s->diag;
    n = sizeof(s->diag);
    break;
  case SHENG_SPATIAL_PARAM_STATUS:
    state = s->status;
    state.mixer_mask = s->configured ? s->config.inputCfg.channels : 0;
    state.mixer_width = __builtin_popcount(state.mixer_mask);
    state.requested_max = s->trackMax;
    if (s->stream) {
      state.index = s->tuning.index;
      state.db = s->tuning.db;
      state.bank = s->tuning.bank;
    }
    state.device = s->device;
    state.flags = (activeLevel ? SHENG_STATUS_ACTIVE : 0) |
                  (s->draining ? SHENG_STATUS_DRAINING : 0);
    state.busy_callbacks =
        atomic_load_explicit(&s->busyCallbacks, memory_order_relaxed);
    v = &state;
    n = sizeof(state);
    break;
  case SPATIALIZER_PARAM_SUPPORTED_LEVELS:
    v = levels;
    n = sizeof(levels);
    break;
  case SPATIALIZER_PARAM_LEVEL:
    v = &activeLevel;
    n = 1;
    break;
  case SPATIALIZER_PARAM_SUPPORTED_SPATIALIZATION_MODES:
    v = modes;
    n = sizeof(modes);
    break;
  case SPATIALIZER_PARAM_HEADTRACKING_SUPPORTED:
    v = &noTracking;
    n = 1;
    break;
  case SPATIALIZER_PARAM_SUPPORTED_CHANNEL_MASKS:
    masks[0] = sizeof(layouts) / sizeof(*layouts);
    memcpy(masks + 1, layouts, sizeof(layouts));
    v = masks;
    n = sizeof(masks);
    break;
  }
  int status = !v ? -ENOTSUP : n > p->vsize || n > *len - header ? -EINVAL : 0;
  r->status = status;
  r->psize = 4;
  r->vsize = status ? 0 : n;
  memcpy(r->data, &key, 4);
  if (!status)
    memcpy(r->data + 4, v, n);
  *len = header + r->vsize;
  return 0;
}
_Static_assert(sizeof(struct sheng_spatial_tuning) == 16, "tuning wire size");
static int set_tuning(Instance *s, const uint8_t *value, size_t size) {
  if (!s->configured || !supported_device(s->device))
    return -ENOTSUP;
  struct sheng_spatial_tuning t;
  if (size != sizeof(t)) {
    forget_tuning(s);
    return -EINVAL;
  }
  memcpy(&t, value, sizeof(t));
  // Bluetooth music uses its own stationary c17 profile and process controls.
  if (headphone_device(s->device) && (t.index != 16 || t.db != 0.f || t.bank != 1)) {
    forget_tuning(s);
    return -ENOTSUP;
  }
  // c17 profile index and bank select assets; attenuation is the port gain in
  // dB.
  if ((t.cap && (!known_cap(t.cap) || (s->trackMax && t.cap != s->trackMax))) ||
      t.index > 16 || t.bank > 1 || !isfinite(t.db) || t.db < -758.f ||
      t.db > 0.f) {
    forget_tuning(s);
    return -ENOTSUP;
  }
  if (!s->tuned || memcmp(&t, &s->tuning, sizeof(t))) {
    int rc = forget_tuning(s);
    if (rc)
      return rc;
    s->tuning = t;
    s->tuned = true;
  }
  return open_if_ready(s);
}
// c17 PlaybackThreadExtImpl::setChannelCount (0x9be58) reduces native masks.
static unsigned track_channels(uint32_t mask) {
  switch (mask >> 30) {
  case 0:
    return __builtin_popcount(mask & 0x33ffffffu);
  case 1:
    return mask & 0xffu;
  case 2:
    return __builtin_popcount(mask & 0x3fffffffu);
  default:
    return 0;
  }
}
static int set_tracks(Instance *s, const uint8_t *values, size_t bytes) {
  unsigned previous = effective_cap(s), maximum = 0;
  if (bytes % sizeof(uint32_t) == 0) {
    for (size_t offset = 0; offset < bytes; offset += sizeof(uint32_t)) {
      uint32_t mask;
      memcpy(&mask, values + offset, sizeof(mask));
      unsigned count = track_channels(mask);
      if (count > maximum)
        maximum = count;
    }
  }
  if (s->device != AUDIO_DEVICE_NONE && !supported_device(s->device))
    return -ENOTSUP;
  s->trackMax = maximum;
  unsigned cap = effective_cap(s);
  if (!maximum || cap != previous ||
      (s->tuned && s->tuning.cap && s->tuning.cap != maximum)) {
    int rc = close_stream(s);
    if (rc)
      return rc;
  }
  if (!bytes || bytes % sizeof(uint32_t))
    return -EINVAL;
  if (!maximum || (s->configured && !known_cap(cap)) ||
      (s->tuned && s->tuning.cap && s->tuning.cap != maximum))
    return -ENOTSUP;
  return open_if_ready(s);
}
static int set_param(Instance *s, uint32_t size, const effect_param_t *p) {
  size_t header = sizeof(*p) + 4;
  if (!p || size < header || p->psize != 4)
    return -EINVAL;
  uint32_t key;
  memcpy(&key, p->data, 4);
  if (p->vsize != size - header) {
    if (key == SHENG_SPATIAL_PARAM_TUNING)
      forget_tuning(s);
    if (key == SPATIALIZER_PARAM_INPUT_CHANNEL_MASK)
      set_tracks(s, NULL, 0);
    return -EINVAL;
  }
  const uint8_t *v = (const uint8_t *)p->data + 4;
  if (key == SHENG_SPATIAL_PARAM_RENDER_MODE) {
    struct sheng_render_mode requested;
    if (p->vsize != sizeof(requested))
      return -EINVAL;
    memcpy(&requested, v, sizeof(requested));
    if (requested.version != 1 || requested.mode != SHENG_RENDER_DRY)
      return -EINVAL;
    if (requested.instance_id != s->status.instance_id)
      return -ESTALE;
    return forget_tuning(s);
  }
  if (key == SHENG_SPATIAL_PARAM_TUNING)
    return set_tuning(s, v, p->vsize);
  if (key == SPATIALIZER_PARAM_LEVEL) {
    if (p->vsize != 1 || *v > SPATIALIZATION_LEVEL_MULTICHANNEL)
      return -EINVAL;
    if (!*v)
      s->trackMax = 0; // AudioFlinger omits empty metadata vectors.
    if (*v && !s->level && s->stream && !s->draining)
      close_stream(s);
    s->level = *v;
    return open_if_ready(s);
  }
  if (key == SPATIALIZER_PARAM_INPUT_CHANNEL_MASK) {
    return set_tracks(s, v, p->vsize);
  }
  return -ENOTSUP;
}
static int dispatch(Instance *s, uint32_t op, uint32_t size, void *p,
                    uint32_t *len, void *reply) {
  if (op == EFFECT_CMD_GET_PARAM)
    return get_param(s, size, p, len, reply);
  if (op == EFFECT_CMD_DUMP)
    return -ENOTSUP; // Optional HIDL debug request has no reply buffer.
  if (op == EFFECT_CMD_SET_INPUT_DEVICE) {
    s->diag.input_device_count++;
    s->diag.input_device = 0;
    if (!p || size != 4)
      return -EINVAL;
    memcpy(&s->diag.input_device, p, 4);
    return -ENOTSUP; // An input notification cannot authorize speaker output.
  }
  if (op == EFFECT_CMD_SET_DEVICE) {
    s->diag.output_device_count++;
    s->diag.output_device = 0;
    if (!p || size != 4)
      return -EINVAL;
    uint32_t previous = s->device;
    memcpy(&s->device, p, 4);
    s->diag.output_device = s->device;
    if ((previous && s->device != previous) || !supported_device(s->device)) {
      s->trackMax = 0;
      int rc = forget_tuning(s);
      if (rc) return rc;
    }
    if (!supported_device(s->device)) return -ENOTSUP;
    return 0;
  }
  if (op == EFFECT_CMD_RESET) {
    if (size)
      return -EINVAL;
    int rc = close_stream(s);
    return rc ? rc : open_if_ready(s);
  }
  if (!reply || !len)
    return -EINVAL;
  if (op == EFFECT_CMD_GET_CONFIG) {
    if (size || !s->configured || *len < sizeof(s->config))
      return -EINVAL;
    memcpy(reply, &s->config, sizeof(s->config));
    *len = sizeof(s->config);
    return 0;
  }
  if (*len < sizeof(int32_t))
    return -EINVAL;
  int rc;
  switch (op) {
  case EFFECT_CMD_INIT:
    if (size)
      return -EINVAL;
    rc = close_stream(s);
    s->enabled = false;
    s->configured = s->tuned = false;
    s->trackMax = 0;
    s->level = 0;
    s->device = 0;
    break;
  case EFFECT_CMD_SET_CONFIG:
    rc = p && size == sizeof(s->config) ? configure(s, p) : -EINVAL;
    break;
  case EFFECT_CMD_SET_PARAM:
    rc = set_param(s, size, p);
    break;
  case EFFECT_CMD_ENABLE:
    rc = size ? -EINVAL : enable(s);
    break;
  case EFFECT_CMD_DISABLE:
    if (size)
      return -EINVAL;
    rc = s->enabled ? 0 : -ENODATA;
    s->draining |= s->enabled && s->stream != NULL;
    s->enabled = false;
    s->trackMax = 0;
    break;
  default:
    return -ENOTSUP;
  }
  memcpy(reply, &rc, sizeof(rc));
  *len = sizeof(rc);
  return 0;
}
static bool optional_command(uint32_t op, uint32_t key) {
  if (op == EFFECT_CMD_DUMP || op == EFFECT_CMD_SET_INPUT_DEVICE)
    return true;
  if (op == EFFECT_CMD_GET_PARAM)
    return key == SPATIALIZER_PARAM_SPATIALIZED_CHANNEL_MASKS;
  return op == EFFECT_CMD_SET_PARAM &&
         (key == SPATIALIZER_PARAM_DISPLAY_ORIENTATION ||
          key == SPATIALIZER_PARAM_HINGE_ANGLE ||
          key == SPATIALIZER_PARAM_FOLD_STATE);
}
static int command(effect_handle_t h, uint32_t op, uint32_t size, void *p,
                   uint32_t *len, void *reply) {
  if (!h)
    return -EINVAL;
  Instance *s = (Instance *)h;
  pthread_mutex_lock(&s->lock);
  // A reconfiguration invalidates the old buffer geometry immediately.
  if (op == EFFECT_CMD_SET_CONFIG || op == EFFECT_CMD_INIT ||
      op == EFFECT_CMD_DISABLE)
    atomic_store_explicit(&s->dryFormat, 0, memory_order_release);
  int rc = dispatch(s, op, size, p, len, reply);
  bool param = op == EFFECT_CMD_SET_PARAM || op == EFFECT_CMD_GET_PARAM;
  uint32_t key = 0;
  if (param && p && size >= sizeof(effect_param_t) + 4 &&
      ((effect_param_t *)p)->psize == 4)
    memcpy(&key, ((effect_param_t *)p)->data, 4);
  int32_t status = rc;
  if (!rc && (param || op == EFFECT_CMD_ENABLE || op == EFFECT_CMD_DISABLE ||
              op == EFFECT_CMD_SET_CONFIG || op == EFFECT_CMD_INIT))
    memcpy(&status, reply, sizeof(status));
  if (op == EFFECT_CMD_SET_CONFIG) {
    s->diag.config_count++;
    s->diag.config_status = status;
    if (!p || size != sizeof(effect_config_t)) {
      s->diag.input = (struct sheng_buffer_fields){0};
      s->diag.output = (struct sheng_buffer_fields){0};
    }
  }
  if (op == EFFECT_CMD_SET_PARAM && key == SHENG_SPATIAL_PARAM_TUNING) {
    s->diag.tuning_count++;
    s->diag.tuning_status = status;
  }
  if (status) {
    if (op != EFFECT_CMD_GET_CONFIG && op != EFFECT_CMD_GET_PARAM)
      s->status.last_control_error = status; // Legacy v1 aggregate.
    struct sheng_command_error e = {op, key, status};
    if (optional_command(op, key))
      s->diag.optional_error = e;
    else
      s->diag.control_error = e;
  }
  uint32_t format = 0;
  if (s->configured && s->enabled) {
    format = s->config.inputCfg.channels;
    if (s->config.outputCfg.accessMode == EFFECT_BUFFER_ACCESS_ACCUMULATE)
      format |= DRY_ADD;
  }
  atomic_store_explicit(&s->dryFormat, format, memory_order_release);
  pthread_mutex_unlock(&s->lock);
  return rc;
}
static int describe(effect_handle_t h, effect_descriptor_t *out) {
  if (!h || !out)
    return -EINVAL;
  *out = descriptor;
  return 0;
}
static struct effect_interface_s ops = {
    .process = process, .command = command, .get_descriptor = describe};
static int lookup(const effect_uuid_t *id, effect_descriptor_t *out) {
  if (!id || !out)
    return -EINVAL;
  if (memcmp(id, &descriptor.uuid, sizeof(*id)))
    return -ENOENT;
  *out = descriptor;
  return 0;
}
static int create(const effect_uuid_t *id, int32_t session, int32_t io,
                  effect_handle_t *out) {
  if (!out)
    return -EINVAL;
  *out = NULL;
  effect_descriptor_t d;
  int rc = lookup(id, &d);
  if (rc)
    return rc;
  if (session != AUDIO_SESSION_OUTPUT_STAGE)
    return -ENOTSUP;
  Instance *s = calloc(1, sizeof(*s));
  if (!s)
    return -ENOMEM;
  rc = pthread_mutex_init(&s->lock, NULL);
  if (rc) {
    free(s);
    return -rc;
  }
  s->status.version = 1;
  s->status.io = io;
  s->status.instance_id =
      ((uint64_t)(uint32_t)getpid() << 32) |
      (1u +
       atomic_fetch_add_explicit(&instance_sequence, 1, memory_order_relaxed));
  s->diag.version = 1;
  s->diag.instance_id = s->status.instance_id;
  atomic_init(&s->busyCallbacks, 0);
  atomic_init(&s->dryFormat, 0);
  s->ops = &ops;
  *out = &s->ops;
  return 0;
}
static int release(effect_handle_t h) {
  if (!h)
    return -EINVAL;
  Instance *s = (Instance *)h;
  int rc = close_stream(s);
  pthread_mutex_destroy(&s->lock);
  free(s);
  return rc;
}
__attribute__((visibility("default"))) audio_effect_library_t
    AUDIO_EFFECT_LIBRARY_INFO_SYM = {.tag = AUDIO_EFFECT_LIBRARY_TAG,
                                     .version = EFFECT_LIBRARY_API_VERSION_3_0,
                                     .name = "sheng OPPO spatializer",
                                     .implementor = "sheng",
                                     .create_effect = create,
                                     .release_effect = release,
                                     .get_descriptor = lookup};
