#include "oreality.h"
#include <hardware/audio_effect.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { BLOCK = SHENG_OREALITY_FRAMES, WORDS = SHENG_OREALITY_SAMPLES };
static const effect_descriptor_t descriptor = {
    .type = {0x41f6c0f4, 0x5d8f, 0x11ec, 0xbf63, {2, 0x42, 0xac, 0x13, 0, 2}},
    .uuid = {0xfa3eb8d7,
             0xa19d,
             0x49d5,
             0x9ad4,
             {0xb4, 0x1d, 0x34, 0xe0, 0x60, 0x72}},
    .apiVersion = EFFECT_CONTROL_API_VERSION,
    .flags = EFFECT_FLAG_TYPE_INSERT,
    .name = "sheng OReality headphone music",
    .implementor = "sheng / OPPO AudioX",
};

typedef struct {
  struct effect_interface_s *ops; // effect_handle_t points at this first member
  pthread_mutex_t lock;
  effect_config_t config;
  sheng_oreality *core;
  enum { IDLE, ACTIVE, DRAIN, FAILED } state;
  int error;
  size_t pos;
  bool received;
  int32_t input[WORDS], ready[WORDS];
} Instance;

static int read_asset(const char *path, size_t bytes, void **data) {
  FILE *fp = fopen(path, "rb");
  if (!fp)
    return -errno;
  *data = malloc(bytes);
  int rc = !*data ? -ENOMEM : 0;
  if (!rc &&
      (fread(*data, 1, bytes, fp) != bytes || fgetc(fp) != EOF || ferror(fp)))
    rc = -EIO;
  fclose(fp);
  return rc;
}

// Only control commands load tuning, allocate model memory or call the loader.
static int start(Instance *s) {
  void *hp = NULL, *room = NULL;
  sheng_oreality *next = NULL;
  int rc = read_asset("/odm/etc/audio/audiox_param/HP_MUSIC.bin",
                      SHENG_OREALITY_HP_BYTES, &hp);
  if (!rc)
    rc = read_asset("/odm/etc/spatializer/SPAT_AUDIOX_ROOMMODEL_MUSIC.bin",
                    SHENG_OREALITY_ROOM_BYTES, &room);
  if (!rc)
    rc = sheng_oreality_open(&next, hp, SHENG_OREALITY_HP_BYTES, room,
                             SHENG_OREALITY_ROOM_BYTES);
  free(hp);
  free(room);
  if (rc)
    return rc;
  rc = sheng_oreality_close(&s->core);
  if (rc) {
    sheng_oreality_close(&next);
    s->state = FAILED;
    return s->error = rc;
  }
  s->core = next;
  s->state = ACTIVE;
  s->pos = 0;
  s->received = false;
  memset(s->ready, 0, sizeof(s->ready));
  return 0;
}

static int stop(Instance *s) {
  if (s->state != ACTIVE)
    return -ENOSYS;
  // Preserve one delayed frame for every accepted input frame. Complete the
  // last partial core call with zeros, retaining only its valid prefix.
  size_t used = 2 * s->pos;
  if (used) {
    memset(s->input + used, 0, (WORDS - used) * sizeof(int32_t));
    int rc = sheng_oreality_process(s->core, s->input, WORDS, s->input, WORDS);
    if (rc) {
      s->state = FAILED;
      return s->error = rc;
    }
    memmove(s->ready, s->ready + used, (WORDS - used) * sizeof(int32_t));
    memcpy(s->ready + WORDS - used, s->input, used * sizeof(int32_t));
  }
  int rc = sheng_oreality_close(&s->core);
  if (rc) {
    s->state = FAILED;
    return s->error = rc;
  }
  s->pos = 0;
  s->state = s->received ? DRAIN : IDLE;
  return rc;
}

static void defaults(Instance *s) {
  buffer_config_t port = {.samplingRate = 48000,
                          .channels = AUDIO_CHANNEL_OUT_STEREO,
                          .format = AUDIO_FORMAT_PCM_32_BIT,
                          .accessMode = EFFECT_BUFFER_ACCESS_READ,
                          .mask = EFFECT_CONFIG_ALL};
  s->config.inputCfg = port;
  port.accessMode = EFFECT_BUFFER_ACCESS_WRITE;
  s->config.outputCfg = port;
}

static int configure_port(buffer_config_t *base, const buffer_config_t *p,
                          bool output) {
  if (p->mask & ~EFFECT_CONFIG_ALL)
    return -EINVAL;
  if ((p->mask & EFFECT_CONFIG_CHANNELS) &&
      p->channels != AUDIO_CHANNEL_OUT_STEREO)
    return -EINVAL;
  if (p->mask & EFFECT_CONFIG_FORMAT) {
    if (p->format != AUDIO_FORMAT_PCM_32_BIT &&
        p->format != AUDIO_FORMAT_PCM_16_BIT)
      return -EINVAL;
    base->format = p->format;
  }
  if ((p->mask & EFFECT_CONFIG_SMP_RATE) && p->samplingRate != 48000)
    return -EINVAL;
  if (p->mask & EFFECT_CONFIG_ACC_MODE) {
    if (output ? (p->accessMode != EFFECT_BUFFER_ACCESS_WRITE &&
                  p->accessMode != EFFECT_BUFFER_ACCESS_ACCUMULATE)
               : p->accessMode != EFFECT_BUFFER_ACCESS_READ)
      return -EINVAL;
    base->accessMode = p->accessMode;
  }
  if (p->mask & EFFECT_CONFIG_BUFFER)
    base->buffer = p->buffer;
  if (!!p->bufferProvider.getBuffer != !!p->bufferProvider.releaseBuffer)
    return -EINVAL;
  base->bufferProvider = p->bufferProvider;
  return 0;
}

static int32_t clamp32(int64_t value) {
  if (value > INT32_MAX)
    return INT32_MAX;
  if (value < INT32_MIN)
    return INT32_MIN;
  return (int32_t)value;
}

// Widen by multiplication (also defined for negative samples). Narrow by
// taking the signed high halfword. Keep the core and its queues entirely Q31.
static void capture(int32_t *dst, const void *src, size_t words, bool s16) {
  if (!s16) {
    memcpy(dst, src, words * sizeof(*dst));
    return;
  }
  const int16_t *pcm = src;
  for (size_t i = 0; i < words; i++)
    dst[i] = (int32_t)pcm[i] * 65536;
}
static void deliver(void *dst, const int32_t *src, size_t words, bool s16,
                    bool add) {
  if (s16) {
    int16_t *pcm = dst;
    for (size_t i = 0; i < words; i++) {
      int32_t v = src[i] >> 16;
      if (add)
        v += pcm[i];
      pcm[i] = v > INT16_MAX   ? INT16_MAX
               : v < INT16_MIN ? INT16_MIN
                               : (int16_t)v;
    }
  } else if (add) {
    int32_t *pcm = dst;
    for (size_t i = 0; i < words; i++)
      pcm[i] = clamp32((int64_t)pcm[i] + src[i]);
  } else
    memcpy(dst, src, words * sizeof(*src));
}

static int render(Instance *s, const uint8_t *in, uint8_t *out, size_t frames) {
  bool add = s->config.outputCfg.accessMode == EFFECT_BUFFER_ACCESS_ACCUMULATE;
  bool s16 = s->config.inputCfg.format == AUDIO_FORMAT_PCM_16_BIT;
  size_t stride = s16 ? 4 : 8;
  while (frames) {
    size_t count = BLOCK - s->pos;
    if (count > frames)
      count = frames;
    if (s->state == IDLE) {
      // Remaining frames in the callback which finished the pending tail.
      capture(s->input, in, 2 * count, s16);
      deliver(out, s->input, 2 * count, s16, add);
    } else {
      if (s->state == ACTIVE) {
        // Capture before writing, including in-place accumulation.
        capture(s->input + 2 * s->pos, in, 2 * count, s16);
        s->received = true;
      }
      deliver(out, s->ready + 2 * s->pos, count * 2, s16, add);
      s->pos += count;
      if (s->pos == BLOCK) {
        s->pos = 0;
        if (s->state == DRAIN)
          s->state = IDLE;
        else {
          int rc =
              sheng_oreality_process(s->core, s->input, WORDS, s->ready, WORDS);
          if (rc) {
            s->state = FAILED;
            return s->error = rc;
          }
        }
      }
    }
    in += stride * count;
    out += stride * count;
    frames -= count;
  }
  return 0;
}
typedef struct {
  audio_buffer_t data;
  const buffer_provider_t *owner;
} Lease;
static int acquire(Lease *b, const audio_buffer_t *arg,
                   const buffer_config_t *cfg, size_t hint) {
  if (arg)
    b->data = *arg;
  else if (cfg->buffer.raw)
    b->data = cfg->buffer;
  else if (cfg->bufferProvider.getBuffer) {
    b->data.frameCount = hint ? hint : cfg->buffer.frameCount;
    int rc =
        cfg->bufferProvider.getBuffer(cfg->bufferProvider.cookie, &b->data);
    if (rc)
      return rc;
    b->owner = &cfg->bufferProvider;
  } else
    return -EINVAL;
  if (!b->data.raw || !b->data.frameCount ||
      b->data.frameCount > PTRDIFF_MAX / 8 ||
      (uintptr_t)b->data.raw % (cfg->format == AUDIO_FORMAT_PCM_16_BIT
                                    ? _Alignof(int16_t)
                                    : _Alignof(int32_t)))
    return -EINVAL;
  return 0;
}
static int put(Lease *b) {
  return b->owner ? b->owner->releaseBuffer(b->owner->cookie, &b->data) : 0;
}
static int process(effect_handle_t h, audio_buffer_t *in, audio_buffer_t *out) {
  if (!h)
    return -EINVAL;
  Instance *s = (Instance *)h;
  if (pthread_mutex_trylock(&s->lock))
    return -EAGAIN;
  int rc = 0;
  if (s->state == FAILED)
    rc = s->error;
  else if (s->state == IDLE)
    rc = -ENODATA;
  Lease a = {0}, b = {0};
  if (!rc)
    rc = acquire(&a, in, &s->config.inputCfg,
                 out ? out->frameCount : s->config.outputCfg.buffer.frameCount);
  if (!rc)
    rc = acquire(&b, out, &s->config.outputCfg, a.data.frameCount);
  if (!rc) {
    uintptr_t x = (uintptr_t)a.data.raw, y = (uintptr_t)b.data.raw;
    size_t frames = a.data.frameCount;
    bool s16 = s->config.inputCfg.format == AUDIO_FORMAT_PCM_16_BIT;
    if (frames != b.data.frameCount ||
        (x != y && (x > y ? x - y : y - x) < frames * (s16 ? 4 : 8)))
      rc = -EINVAL;
    else
      rc = render(s, a.data.u8, b.data.u8, frames);
  }
  // An invalid descriptor or failed peer acquisition consumed neither port.
  // A core failure may have produced a prefix; discard this callback.
  if (rc)
    a.data.frameCount = b.data.frameCount = 0;
  int release_out = put(&b);
  int release_in = put(&a);
  if (!rc && (release_in || release_out)) {
    s->state = FAILED;
    rc = s->error = release_out ? release_out : release_in;
  }
  pthread_mutex_unlock(&s->lock);
  return rc;
}

static int control(Instance *s, uint32_t cmd, uint32_t size, void *data,
                   uint32_t *capacity, void *reply) {
  if (cmd == EFFECT_CMD_GET_CONFIG) {
    if (size || !reply || !capacity || *capacity < sizeof(s->config))
      return -EINVAL;
    memcpy(reply, &s->config, sizeof(s->config));
    *capacity = sizeof(s->config);
    return 0;
  }
  if (cmd == EFFECT_CMD_RESET) {
    if (size)
      return -EINVAL;
    if (capacity)
      *capacity = 0;
    if (s->state == ACTIVE || s->state == FAILED)
      return start(s);
    s->state = IDLE;
    return 0;
  }
  if (cmd != EFFECT_CMD_SET_CONFIG && cmd != EFFECT_CMD_ENABLE &&
      cmd != EFFECT_CMD_DISABLE && cmd != EFFECT_CMD_INIT)
    return -EINVAL;
  if (!reply || !capacity || *capacity < sizeof(int32_t) ||
      (cmd == EFFECT_CMD_SET_CONFIG ? (size != sizeof(effect_config_t) || !data)
                                    : size != 0))
    return -EINVAL;
  int32_t rc = 0;
  switch (cmd) {
  case EFFECT_CMD_SET_CONFIG: {
    effect_config_t next = s->config, requested;
    memcpy(&requested, data, sizeof(requested));
    if (s->state != IDLE)
      rc = -EBUSY;
    if (!rc)
      rc = configure_port(&next.inputCfg, &requested.inputCfg, false);
    if (!rc)
      rc = configure_port(&next.outputCfg, &requested.outputCfg, true);
    if (!rc && next.inputCfg.format != next.outputCfg.format)
      rc = -EINVAL;
    if (!rc)
      s->config = next;
    break;
  }
  case EFFECT_CMD_INIT:
    rc = sheng_oreality_close(&s->core);
    defaults(s);
    s->state = IDLE;
    break;
  case EFFECT_CMD_ENABLE:
    rc = s->state == ACTIVE ? -ENOSYS : start(s);
    break;
  case EFFECT_CMD_DISABLE:
    rc = stop(s);
    break;
  }
  memcpy(reply, &rc, sizeof(rc));
  *capacity = sizeof(rc);
  return 0;
}
static int command(effect_handle_t h, uint32_t cmd, uint32_t size, void *data,
                   uint32_t *capacity, void *reply) {
  if (!h)
    return -EINVAL;
  Instance *s = (Instance *)h;
  pthread_mutex_lock(&s->lock);
  int rc = control(s, cmd, size, data, capacity, reply);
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
static int lookup(const effect_uuid_t *uuid, effect_descriptor_t *out) {
  if (!uuid || !out)
    return -EINVAL;
  if (memcmp(uuid, &descriptor.uuid, sizeof(*uuid)))
    return -ENOENT;
  *out = descriptor;
  return 0;
}
static int create(const effect_uuid_t *uuid, int32_t session, int32_t io,
                  effect_handle_t *handle) {
  (void)session;
  (void)io;
  if (!handle)
    return -EINVAL;
  *handle = NULL;
  effect_descriptor_t ignored;
  int rc = lookup(uuid, &ignored);
  if (rc)
    return rc;
  Instance *s = calloc(1, sizeof(*s));
  if (!s)
    return -ENOMEM;
  rc = pthread_mutex_init(&s->lock, NULL);
  if (rc) {
    free(s);
    return -rc;
  }
  defaults(s);
  s->ops = &ops;
  *handle = &s->ops;
  return 0;
}
static int release(effect_handle_t h) {
  if (!h)
    return -EINVAL;
  // The factory has quiesced process/command before releasing this handle.
  Instance *s = (Instance *)h;
  int rc = sheng_oreality_close(&s->core);
  pthread_mutex_destroy(&s->lock);
  free(s);
  return rc;
}
__attribute__((visibility(
    "default"))) audio_effect_library_t AUDIO_EFFECT_LIBRARY_INFO_SYM = {
    .tag = AUDIO_EFFECT_LIBRARY_TAG,
    .version = EFFECT_LIBRARY_API_VERSION_3_0,
    .name = "sheng OReality",
    .implementor = "sheng",
    .create_effect = create,
    .release_effect = release,
    .get_descriptor = lookup,
};
