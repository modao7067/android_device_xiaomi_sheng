// SPDX-License-Identifier: Apache-2.0
#include "aeli.h"
#include <dlfcn.h>
#include <errno.h>
#include <math.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <system/audio_effects/effect_spatializer.h>
#include <unistd.h>

#define CHECK(e)                                                               \
  do {                                                                         \
    if (!(e)) {                                                                \
      fprintf(stderr, "line %d: %s\n", __LINE__, #e);                          \
      exit(1);                                                                 \
    }                                                                          \
  } while (0)
static effect_handle_t h;
static int status(uint32_t op, void *p, unsigned n) {
  int reply = 1234;
  uint32_t len = sizeof(reply);
  int rc = (*h)->command(h, op, n, p, &len, &reply);
  CHECK(rc == 0 && len == sizeof(reply));
  return reply;
}
static int route(uint32_t dev) {
  return (*h)->command(h, EFFECT_CMD_SET_DEVICE, 4, &dev, NULL, NULL);
}
static int level(uint8_t val) {
  uint32_t buf[] = {0, 4, 1, SPATIALIZER_PARAM_LEVEL, 0};
  memcpy(buf + 4, &val, 1);
  return status(EFFECT_CMD_SET_PARAM, buf, 17);
}
static void query(uint32_t key, const void *expected, unsigned n) {
  uint32_t buf[] = {0, 4, 64, key}, result[20] = {};
  uint32_t len = sizeof(result);
  CHECK(
      !(*h)->command(h, EFFECT_CMD_GET_PARAM, sizeof(buf), buf, &len, result));
  CHECK(result[1] == 4 && result[2] == n && result[3] == key && len == 16 + n);
  if (expected)
    CHECK(!result[0] && !memcmp(result + 4, expected, n));
  else
    CHECK((int)result[0] == -ENOTSUP);
}
static int tuning(const struct sheng_spatial_tuning *t, unsigned size) {
  uint32_t buf[8] = {0, 4, size, SHENG_SPATIAL_PARAM_TUNING};
  CHECK(size <= sizeof(*t));
  memcpy(buf + 4, t, size);
  return status(EFFECT_CMD_SET_PARAM, buf, 16 + size);
}
static int tracks(const uint32_t *masks, unsigned count) {
  uint32_t frame[8] = {0, 4, 4 * count, SPATIALIZER_PARAM_INPUT_CHANNEL_MASK};
  CHECK(count <= 4);
  if (count)
    memcpy(frame + 4, masks, 4 * count);
  return status(EFFECT_CMD_SET_PARAM, frame, 16 + 4 * count);
}
static struct sheng_spatial_status snapshot(void) {
  uint32_t req[] = {0, 4, sizeof(struct sheng_spatial_status),
                    SHENG_SPATIAL_PARAM_STATUS};
  uint32_t reply[4 + sizeof(struct sheng_spatial_status) / 4] = {};
  uint32_t len = sizeof(reply);
  CHECK(!(*h)->command(h, EFFECT_CMD_GET_PARAM, sizeof(req), req, &len, reply));
  CHECK(len == sizeof(reply) && !reply[0] && reply[1] == 4 &&
        reply[2] == sizeof(struct sheng_spatial_status) && reply[3] == req[3]);
  struct sheng_spatial_status state;
  memcpy(&state, reply + 4, sizeof(state));
  CHECK(state.version == 1 && state.io == 1 && state.instance_id);
  return state;
}
static struct sheng_spatial_diagnostics diagnostics(void) {
  struct sheng_spatial_diagnostics diag;
  uint32_t req[] = {0, 4, sizeof(diag), SHENG_SPATIAL_PARAM_DIAGNOSTICS};
  uint32_t reply[4 + sizeof(diag) / 4] = {}, len = sizeof(reply);
  CHECK(!(*h)->command(h, EFFECT_CMD_GET_PARAM, sizeof(req), req, &len, reply));
  CHECK(len == sizeof(reply) && !reply[0] && reply[1] == 4 &&
        reply[2] == sizeof(diag) && reply[3] == req[3]);
  memcpy(&diag, reply + 4, sizeof(diag));
  CHECK(diag.version == 1 && diag.instance_id == snapshot().instance_id);
  return diag;
}
static void pending(void) {
  float in[12] = {0.25f}, out[2] = {0.5f, -0.5f};
  audio_buffer_t a = {.frameCount = 1, .f32 = in},
                 b = {.frameCount = 1, .f32 = out};
  struct sheng_spatial_status before = snapshot();
  struct sheng_spatial_diagnostics diag = diagnostics();
  bool enabled = diag.state_flags & SHENG_DIAG_ENABLE_REQUESTED;
  bool add = diag.output.access == EFFECT_BUFFER_ACCESS_ACCUMULATE;
  CHECK((*h)->process(h, &a, &b) == (enabled ? 0 : -ENODATA));
  struct sheng_spatial_status after = snapshot();
  CHECK(before.wet_frames == after.wet_frames &&
        before.input_signal_callbacks == after.input_signal_callbacks &&
        before.output_signal_callbacks == after.output_signal_callbacks &&
        !(after.flags & SHENG_STATUS_ACTIVE));
  CHECK(out[0] == (!enabled ? 0.5f : add ? 0.75f : 0.25f));
  CHECK(out[1] == (!enabled || add ? -0.5f : 0.f));
  query(SPATIALIZER_PARAM_LEVEL, (uint8_t[]){0}, 1);
}
static int set_mode(struct sheng_render_mode mode) {
  uint32_t req[8] = {0, 4, sizeof(mode), SHENG_SPATIAL_PARAM_RENDER_MODE};
  memcpy(req + 4, &mode, sizeof(mode));
  return status(EFFECT_CMD_SET_PARAM, req, sizeof(req));
}

// One tagged impulse per position in each accepted mixer layout. Include both
// exact alias and separate buffers with the same WRITE or ACCUMULATE contract.
static void check_dry_pcm(unsigned width, bool add) {
  static const float weights[12][2] = {
      {1, 0},         {0, 1},         {M_SQRT1_2, M_SQRT1_2}, {.5f, .5f},
      {M_SQRT1_2, 0}, {0, M_SQRT1_2}, {M_SQRT1_2, 0},         {0, M_SQRT1_2},
      {1, 0},         {0, 1},         {M_SQRT1_2, 0},         {0, M_SQRT1_2}};
  const struct sheng_spatial_status before = snapshot();
  CHECK(!before.stream_cap && !before.flags);
  for (unsigned alias = 0; alias <= 1; ++alias) {
    float input[12 * 12 + 2], separate[2 * 12 + 2], original[12 * 12 + 2];
    for (size_t i = 0; i < sizeof(input) / sizeof(float); ++i)
      input[i] = 3.f;
    for (size_t i = 0; i < sizeof(separate) / sizeof(float); ++i)
      separate[i] = .125f;
    float *src = input + 1, *dst = alias ? src : separate + 1;
    memset(src, 0, width * width * sizeof(float));
    for (unsigned i = 0; i < width; ++i)
      src[i * width + i] = .25f;
    memcpy(original, input, sizeof(input));
    float expected[24];
    for (unsigned i = 0; i < width; ++i)
      for (unsigned ch = 0; ch < 2; ++ch)
        expected[2 * i + ch] =
            .25f * weights[i][ch] + (add ? dst[2 * i + ch] : 0.f);
    audio_buffer_t in = {.frameCount = width, .f32 = src},
                   out = {.frameCount = width, .f32 = dst};
    CHECK(!(*h)->process(h, &in, &out));
    for (unsigned i = 0; i < width * 2; ++i)
      CHECK(fabsf(dst[i] - expected[i]) < 1e-6f);
    if (alias) {
      CHECK(input[0] == original[0]);
      size_t end = 1 + 2 * width;
      CHECK(!memcmp(input + end, original + end,
                    sizeof(input) - end * sizeof(float)));
    } else {
      CHECK(!memcmp(input, original, sizeof(input)) && separate[0] == .125f &&
            separate[2 * width + 1] == .125f);
    }
    out.f32 = src + 1;
    CHECK((*h)->process(h, &in, &out) == -EINVAL);
    out.f32 = src - 1;
    CHECK((*h)->process(h, &in, &out) == -EINVAL);
    out.f32 = dst;
    out.frameCount = width - 1;
    CHECK((*h)->process(h, &in, &out) == -EINVAL);
    out.frameCount = in.frameCount = SIZE_MAX;
    CHECK((*h)->process(h, &in, &out) == -EINVAL);
  }
  struct sheng_spatial_status after = snapshot();
  CHECK(after.wet_frames == before.wet_frames &&
        after.input_signal_callbacks == before.input_signal_callbacks &&
        after.output_signal_callbacks == before.output_signal_callbacks);
}

// Put the last readable input and output samples against inaccessible pages.
static void check_buffer_ends(unsigned width, bool add) {
  size_t page = sysconf(_SC_PAGESIZE);
  char *mem = mmap(NULL, page * 4, PROT_READ | PROT_WRITE,
                   MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
  CHECK(mem != MAP_FAILED && !mprotect(mem + page, page, PROT_NONE) &&
        !mprotect(mem + 3 * page, page, PROT_NONE));
  const size_t frames = 37;
  float *src = (float *)(mem + page) - frames * width;
  float *dst = (float *)(mem + 3 * page) - frames * 2;
  for (size_t i = 0; i < frames; ++i) {
    src[i * width] = .375f;
    src[i * width + 1] = -.25f;
    dst[2 * i] = dst[2 * i + 1] = .125f;
  }
  audio_buffer_t in = {.frameCount = frames, .f32 = src},
                 out = {.frameCount = frames, .f32 = dst};
  CHECK(!(*h)->process(h, &in, &out));
  for (size_t i = 0; i < frames; ++i)
    CHECK(dst[2 * i] == (add ? .5f : .375f) &&
          dst[2 * i + 1] == (add ? -.125f : -.25f));
  CHECK(!munmap(mem, 4 * page));
}

static atomic_bool stop_control;
static void *repeat_clear(void *arg) {
  while (!atomic_load(&stop_control))
    CHECK(!set_mode(*(struct sheng_render_mode *)arg));
  return NULL;
}

static void check_concurrent_clear(struct sheng_render_mode dry) {
  pthread_t control;
  float src[6] = {.25f, -.125f}, dst[2];
  audio_buffer_t in = {.frameCount = 1, .f32 = src},
                 out = {.frameCount = 1, .f32 = dst};
  uint32_t before = snapshot().busy_callbacks;
  CHECK(!pthread_create(&control, NULL, repeat_clear, &dry));
  unsigned n = 0;
  do {
    for (unsigned i = 0; i < 512; ++i) {
      dst[0] = dst[1] = 0;
      CHECK(!(*h)->process(h, &in, &out) && dst[0] == src[0] &&
            dst[1] == src[1]);
    }
  } while (++n < 1024 && snapshot().busy_callbacks == before);
  atomic_store(&stop_control, true);
  CHECK(!pthread_join(control, NULL));
  CHECK(snapshot().busy_callbacks > before);
}
static uint32_t track_for_cap(unsigned cap) {
  switch (cap) {
  case 2:
    return 3;
  case 4:
    return 0x33;
  case 6:
    return 0x3f;
  case 8:
    return 0x63f;
  case 12:
    return 0x2d63f;
  default:
    CHECK(0);
    return 0;
  }
}

// Keep the generator in lockstep with headphones/reference.cpp, including the
// PRNG advances on muted channels and silence. The PCM file is the donor
// output.
static float bt_input(size_t frame, unsigned ch, unsigned width,
                      uint32_t *rng) {
  size_t block = frame / 480;
  *rng = *rng * 1664525u + 1013904223u;
  if (block == 0 || block >= width + 7 || (block <= width && ch != block - 1))
    return 0.f;
  if (block == width + 4)
    return ((int)((frame % 480 + ch) % 3) - 1) * 1.25f;
  return ((int)(*rng >> 8) - 8388608) * 0x1p-24f;
}

// Compare both output lanes starting with the delay block and ending with
// the last buffered frame. An unaligned stop in a silent input block has the
// same valid donor prefix after the adapter pads its final input with zeros.
static void compare_bt_frames(const float *reference, size_t frames,
                              unsigned width) {
  const unsigned chunks[] = {17, 479, 721, 1, 267};
  uint32_t rng = 0x198001u;
  unsigned active[2] = {}, tail = 0;
  uint64_t initial = snapshot().wet_frames;
  for (size_t pos = 0, step = 0; pos < frames + 480; ++step) {
    bool drain = pos >= frames;
    if (pos == frames) {
      CHECK(!level(0) && !status(EFFECT_CMD_DISABLE, NULL, 0));
      CHECK(snapshot().flags == SHENG_STATUS_DRAINING);
    }
    size_t n = chunks[step % 5], left = (drain ? frames + 480 : frames) - pos;
    if (n > left)
      n = left;
    float input[721 * 12], output[721 * 2];
    if (!drain)
      for (size_t i = 0; i < n; ++i)
        for (unsigned ch = 0; ch < width; ++ch)
          input[i * width + ch] = bt_input(pos + i, ch, width, &rng);
    float *dst = step % 2 && !drain ? input : output;
    if (dst == output)
      for (size_t i = 0; i < n * 2; ++i)
        dst[i] = NAN;
    audio_buffer_t a = {.frameCount = n, .f32 = input},
                   b = {.frameCount = n, .f32 = dst};
    CHECK(!(*h)->process(h, &a, &b));
    for (size_t i = 0; i < n; ++i)
      for (unsigned ch = 0; ch < 2; ++ch) {
        size_t frame = pos + i;
        float want = frame < 480 ? 0.f : reference[2 * (frame - 480) + ch];
        float got = dst[2 * i + ch];
        if (memcmp(&got, &want, sizeof(got)) || !isfinite(got)) {
          fprintf(stderr,
                  "BT PCM mismatch output frame %zu lane %u: %a != %a\n", frame,
                  ch, got, want);
          exit(1);
        }
        active[ch] += got != 0;
        if (frame >= (width + 8) * 480)
          tail += got != 0;
      }
    pos += n;
  }
  float samples[12] = {};
  audio_buffer_t a = {.frameCount = 1, .f32 = samples};
  CHECK((*h)->process(h, &a, &a) == -ENODATA);
  CHECK(snapshot().wet_frames - initial == frames && active[0] && active[1] &&
        tail);
}

static void bt_dry_route(uint32_t device, uint32_t track, unsigned width,
                         struct sheng_render_mode dry) {
  CHECK(!route(device));
  struct sheng_spatial_status state = snapshot();
  CHECK(state.device == device && !state.requested_max && !state.stream_cap &&
        !state.flags);
  query(SHENG_SPATIAL_PARAM_RENDER_MODE, &dry, sizeof(dry));
  CHECK(!tracks(
      &track,
      1)); // Sending fresh metadata alone must never restart wet processing.
  check_dry_pcm(width, false);
}

static void replay_bt(const char *file, uint32_t device, unsigned mask,
                      unsigned cap) {
  CHECK(device == AUDIO_DEVICE_OUT_BLUETOOTH_A2DP ||
        device == AUDIO_DEVICE_OUT_BLUETOOTH_A2DP_HEADPHONES ||
        device == AUDIO_DEVICE_OUT_BLE_HEADSET);
  unsigned width = __builtin_popcount(mask);
  uint32_t track = track_for_cap(cap);
  const size_t frames = (width + 14) * 480;
  float *reference = calloc(frames * 2, sizeof(float));
  FILE *f = fopen(file, "rb");
  CHECK(reference && f &&
        fread(reference, 2 * sizeof(float), frames, f) == frames &&
        fgetc(f) == EOF && !ferror(f));
  CHECK(!fclose(f));
  struct sheng_render_mode dry = {1, SHENG_RENDER_DRY, snapshot().instance_id};
  struct sheng_render_mode wet = {1, SHENG_RENDER_TUNED, dry.instance_id};
  struct sheng_spatial_tuning tune = {0, 16, 0.f, 1}, speaker = {0, 8, -9.f, 1};
  CHECK(!route(device) && !level(1) && !status(EFFECT_CMD_ENABLE, NULL, 0));
  CHECK(!tracks(&track, 1));
  CHECK(tuning(&speaker, sizeof(speaker)) == -ENOTSUP);
  check_dry_pcm(width, false);
  for (unsigned pass = 0; pass < 2; ++pass) {
    CHECK(!tuning(&tune, sizeof(tune)));
    query(SHENG_SPATIAL_PARAM_RENDER_MODE, &wet, sizeof(wet));
    struct sheng_spatial_status state = snapshot();
    CHECK(state.device == device && state.flags == SHENG_STATUS_ACTIVE &&
          state.mixer_mask == mask && state.requested_max == cap &&
          state.stream_cap == (cap < width ? cap : width));
    CHECK(state.index == 16 && state.db == 0.f && state.bank == 1);
    compare_bt_frames(reference, frames - (pass ? 137 : 0), width);
    CHECK(!set_mode(dry));
    CHECK(!status(EFFECT_CMD_ENABLE, NULL, 0) && !level(1) &&
          !tracks(&track, 1));
    check_dry_pcm(width, false);
  }
  free(reference);

  // Clear with audible wet history and a partially filled donor block.
  CHECK(!tuning(&tune, sizeof(tune)) &&
        snapshot().flags == SHENG_STATUS_ACTIVE);
  float signal[480 * 12], stereo[480 * 2];
  uint32_t rng = 0x198001u;
  bool heard = false;
  for (unsigned block = 0; block < 4; ++block) {
    size_t n = block == 3 ? 97 : 480;
    for (size_t i = 0; i < n; ++i)
      for (unsigned ch = 0; ch < width; ++ch)
        signal[i * width + ch] =
            bt_input(480 + block * 480 + i, ch, width, &rng);
    audio_buffer_t in = {.frameCount = n, .f32 = signal},
                   out = {.frameCount = n, .f32 = stereo};
    CHECK(!(*h)->process(h, &in, &out));
    for (size_t i = 0; i < 2 * n; ++i)
      heard |= stereo[i] != 0.f;
  }
  CHECK(heard);
  CHECK(!set_mode(dry));
  query(SHENG_SPATIAL_PARAM_RENDER_MODE, &dry, sizeof(dry));
  CHECK(snapshot().requested_max == cap);
  check_dry_pcm(width, false);
  CHECK(!tuning(&tune, sizeof(tune)) &&
        snapshot().flags == SHENG_STATUS_ACTIVE);
  uint32_t other = device == AUDIO_DEVICE_OUT_BLE_HEADSET
                       ? AUDIO_DEVICE_OUT_BLUETOOTH_A2DP_HEADPHONES
                       : AUDIO_DEVICE_OUT_BLE_HEADSET;
  bt_dry_route(other, track, width, dry);
  CHECK(!tuning(&tune, sizeof(tune)) &&
        snapshot().flags == SHENG_STATUS_ACTIVE);
  bt_dry_route(AUDIO_DEVICE_OUT_SPEAKER, track, width, dry);
  CHECK(!tuning(&speaker, sizeof(speaker)) &&
        snapshot().flags == SHENG_STATUS_ACTIVE);
  bt_dry_route(device, track, width, dry);
}
int main(int argc, char **argv) {
  bool bt = argc == 7 && !strcmp(argv[4], "bt");
  CHECK(bt || ((argc == 5 || argc == 8 || argc == 9) &&
               (!strcmp(argv[4], "write") || !strcmp(argv[4], "inplace") ||
                !strcmp(argv[4], "add"))));
  void *so = dlopen(argv[1], RTLD_NOW);
  if (!so)
    fprintf(stderr, "%s\n", dlerror());
  CHECK(so);
  audio_effect_library_t *lib = dlsym(so, AUDIO_EFFECT_LIBRARY_INFO_SYM_AS_STR);
  effect_uuid_t uuid = SHENG_SPATIAL_UUID;
  effect_descriptor_t d;
  CHECK(lib && lib->tag == AUDIO_EFFECT_LIBRARY_TAG &&
        !lib->get_descriptor(&uuid, &d));
  CHECK(!memcmp(&d.type, FX_IID_SPATIALIZER, sizeof(d.type)) &&
        lib->get_descriptor(FX_IID_SPATIALIZER, &d) == -ENOENT);
  CHECK(lib->create_effect(&uuid, AUDIO_SESSION_OUTPUT_MIX, 1, &h) ==
            -ENOTSUP &&
        !h);
  CHECK(!lib->create_effect(&uuid, AUDIO_SESSION_OUTPUT_STAGE, 1, &h));
  CHECK(!status(EFFECT_CMD_INIT, NULL, 0));
  query(SPATIALIZER_PARAM_SUPPORTED_LEVELS, (uint8_t[]){2, 0, 1}, 3);
  query(SPATIALIZER_PARAM_SUPPORTED_SPATIALIZATION_MODES,
        (uint8_t[]){2, SPATIALIZATION_MODE_TRANSAURAL,
                    SPATIALIZATION_MODE_BINAURAL},
        3);
  query(SPATIALIZER_PARAM_SUPPORTED_CHANNEL_MASKS,
        (uint32_t[]){4, 3, 0x3f, 0x63f, 0x2d63f}, 20);
  query(SPATIALIZER_PARAM_HEADTRACKING_SUPPORTED, (uint8_t[]){0}, 1);
  query(SPATIALIZER_PARAM_SPATIALIZED_CHANNEL_MASKS, NULL, 0);
  uint32_t padded[] = {0, 4, 4, SPATIALIZER_PARAM_SUPPORTED_LEVELS, 0},
           response[5] = {};
  uint32_t length = sizeof(response);
  CHECK(!(*h)->command(h, EFFECT_CMD_GET_PARAM, sizeof(padded), padded, &length,
                       response));
  CHECK(length == 19 && !response[0] && response[2] == 3);
  length = 16;
  CHECK(!(*h)->command(h, EFFECT_CMD_GET_PARAM, 16, padded, &length, response));
  CHECK(length == 16 && (int)response[0] == -EINVAL);
  CHECK(level(2) == -EINVAL);
  unsigned mask = strtoul(argv[3], NULL, 16), width = __builtin_popcount(mask);
  int add = !strcmp(argv[4], "add"), inplace = !strcmp(argv[4], "inplace");
  effect_config_t cfg = {0};
  cfg.inputCfg = (buffer_config_t){.mask = EFFECT_CONFIG_ALL,
                                   .format = AUDIO_FORMAT_PCM_FLOAT,
                                   .accessMode = EFFECT_BUFFER_ACCESS_READ,
                                   .samplingRate = 48000,
                                   .channels = mask};
  cfg.outputCfg = cfg.inputCfg;
  cfg.outputCfg.accessMode =
      add ? EFFECT_BUFFER_ACCESS_ACCUMULATE : EFFECT_BUFFER_ACCESS_WRITE;
  cfg.outputCfg.channels = 0x33;
  CHECK(status(EFFECT_CMD_SET_CONFIG, &cfg, sizeof(cfg)) == -EINVAL);
  struct sheng_spatial_diagnostics diag = diagnostics();
  CHECK(diag.config_count == 1 && diag.config_status == -EINVAL &&
        !(diag.state_flags & SHENG_DIAG_CONFIGURED));
  CHECK(diag.input.channels == mask && diag.output.channels == 0x33 &&
        diag.input.rate == 48000 &&
        diag.output.valid_fields == EFFECT_CONFIG_ALL);
  cfg.outputCfg.channels = 3;
  cfg.inputCfg.samplingRate = 44100;
  CHECK(status(EFFECT_CMD_SET_CONFIG, &cfg, sizeof(cfg)) == -EINVAL);
  cfg.inputCfg.samplingRate = 48000;
  cfg.outputCfg.format = AUDIO_FORMAT_PCM_16_BIT;
  CHECK(status(EFFECT_CMD_SET_CONFIG, &cfg, sizeof(cfg)) == -EINVAL);
  cfg.outputCfg.format = AUDIO_FORMAT_PCM_FLOAT;
  cfg.inputCfg.channels = 0x33;
  CHECK(status(EFFECT_CMD_SET_CONFIG, &cfg, sizeof(cfg)) == -EINVAL);
  cfg.inputCfg.channels = mask;
  CHECK(!status(EFFECT_CMD_SET_CONFIG, &cfg, sizeof(cfg)));
  if (bt) {
    char *end;
    unsigned long device = strtoul(argv[5], &end, 10);
    CHECK(*argv[5] && !*end && device <= UINT32_MAX);
    unsigned long cap = strtoul(argv[6], &end, 10);
    CHECK(*argv[6] && !*end && cap <= 12);
    replay_bt(argv[2], device, mask, cap);
    CHECK(!lib->release_effect(h) && !dlclose(so));
    printf("PASS bt device=%#lx mask=%#x cap=%lu frames=%u partial=%u "
           "latency=480\n",
           device, mask, cap, (width + 14) * 480, (width + 14) * 480 - 137);
    return 0;
  }
  struct sheng_spatial_tuning tune = {width, 8, -9, 1};
  if (argc >= 8) {
    tune.cap = strtoul(argv[5], NULL, 10);
    tune.index = strtoul(argv[6], NULL, 10);
    tune.db = strtof(argv[7], NULL);
    if (argc == 9)
      tune.bank = strtoul(argv[8], NULL, 10);
  }
  unsigned request = tune.cap;
  uint32_t track = track_for_cap(request);
  tune.cap = 0;
  CHECK(tuning(&tune, sizeof(tune)) == -ENOTSUP);
  uint32_t inputDevice = AUDIO_DEVICE_IN_BUILTIN_MIC;
  CHECK((*h)->command(h, EFFECT_CMD_SET_INPUT_DEVICE, 4, &inputDevice, NULL,
                      NULL) == -ENOTSUP);
  CHECK(tuning(&tune, sizeof(tune)) == -ENOTSUP);
  uint32_t fd = 1;
  CHECK((*h)->command(h, EFFECT_CMD_DUMP, 4, &fd, NULL, NULL) == -ENOTSUP);
  diag = diagnostics();
  CHECK(diag.config_status == 0 && diag.input.channels == mask &&
        diag.output.channels == 3 &&
        diag.input.format == AUDIO_FORMAT_PCM_FLOAT &&
        diag.output.access == cfg.outputCfg.accessMode);
  CHECK(diag.state_flags == SHENG_DIAG_CONFIGURED &&
        !diag.output_device_count && diag.input_device_count == 1 &&
        diag.input_device == inputDevice && snapshot().device == 0);
  CHECK(diag.tuning_count == 2 && diag.tuning_status == -ENOTSUP &&
        diag.control_error.command == EFFECT_CMD_SET_PARAM &&
        diag.control_error.key == SHENG_SPATIAL_PARAM_TUNING &&
        diag.control_error.status == -ENOTSUP &&
        diag.optional_error.command == EFFECT_CMD_DUMP &&
        diag.optional_error.status == -ENOTSUP);
  CHECK(
      !status(EFFECT_CMD_ENABLE, NULL, 0)); // Dry while waiting for SET_DEVICE.
  struct sheng_render_mode dry = {1, SHENG_RENDER_DRY, snapshot().instance_id};
  query(SHENG_SPATIAL_PARAM_RENDER_MODE, &dry, sizeof(dry));
  check_dry_pcm(width, add);
  CHECK(!route(AUDIO_DEVICE_OUT_SPEAKER));
  int reply = 0;
  length = sizeof(reply);
  CHECK((*h)->command(h, EFFECT_CMD_FIRST_PROPRIETARY, sizeof(tune), &tune,
                      &length, &reply) == -ENOTSUP);
  CHECK(!status(EFFECT_CMD_ENABLE, NULL, 0));
  CHECK(!level(1));
  pending();
  CHECK(!tracks(&track, 1));
  pending(); // All prerequisites except tuning are present.
  CHECK(!status(EFFECT_CMD_DISABLE, NULL, 0));
  CHECK(!tuning(&tune, sizeof(tune)));
  pending();
  CHECK(tracks((uint32_t[]){1}, 1) == -ENOTSUP);
  CHECK(!status(EFFECT_CMD_ENABLE, NULL, 0));
  pending();
  CHECK(!tracks(&track, 1));
  query(SPATIALIZER_PARAM_LEVEL, (uint8_t[]){1}, 1);
  struct sheng_render_mode wet = dry;
  wet.mode = SHENG_RENDER_TUNED;
  query(SHENG_SPATIAL_PARAM_RENDER_MODE, &wet, sizeof(wet));
  CHECK(set_mode(wet) == -EINVAL);
  struct sheng_render_mode unknown = dry;
  unknown.version++;
  CHECK(set_mode(unknown) == -EINVAL);
  uint32_t short_mode[] = {0, 4, 4, SHENG_SPATIAL_PARAM_RENDER_MODE, 0};
  CHECK(status(EFFECT_CMD_SET_PARAM, short_mode, sizeof(short_mode)) ==
        -EINVAL);
  struct sheng_render_mode stale = dry;
  stale.instance_id++;
  CHECK(set_mode(stale) == -ESTALE);
  query(SHENG_SPATIAL_PARAM_RENDER_MODE, &wet, sizeof(wet));
  float impulse[12] = {.125f}, output[2] = {};
  audio_buffer_t probeIn = {.frameCount = 1, .f32 = impulse},
                 probeOut = {.frameCount = 1, .f32 = output};
  CHECK(!(*h)->process(h, &probeIn, &probeOut) && snapshot().wet_frames == 1);
  CHECK(!set_mode(dry) && !set_mode(dry));
  query(SHENG_SPATIAL_PARAM_RENDER_MODE, &dry, sizeof(dry));
  CHECK(!(diagnostics().state_flags & SHENG_DIAG_TUNED));
  CHECK(snapshot().requested_max == request &&
        snapshot().device == AUDIO_DEVICE_OUT_SPEAKER);
  check_dry_pcm(width, add);
  check_buffer_ends(width, add);
  if (width == 6 && request == 6 && tune.index == 8 && tune.db == -9 && !add &&
      !inplace)
    check_concurrent_clear(dry);
  CHECK(!tuning(&tune, sizeof(tune)) &&
        snapshot().flags == SHENG_STATUS_ACTIVE);
  struct sheng_spatial_tuning legacy = tune;
  legacy.cap = request;
  CHECK(!tuning(&legacy, sizeof(legacy)));
  unsigned other = request == 2 ? 6 : 2;
  uint32_t otherMask = other == 6 ? 0x3f : 3;
  CHECK(tracks(&otherMask, 1) == -ENOTSUP);
  pending();
  CHECK(tuning(&legacy, sizeof(legacy)) == -ENOTSUP);
  CHECK(!tracks(&track, 1));
  pending();
  CHECK(!tuning(&tune, sizeof(tune)));
  const struct sheng_spatial_tuning invalid[] = {
      {3, 8, -9, 1},   {0, 17, -9, 1},    {0, 8, NAN, 1},      {0, 8, -9, 2},
      {0, 0, -759, 0}, {0, 16, 0.01f, 1}, {0, 8, -INFINITY, 1}};
  for (unsigned i = 0; i < sizeof(invalid) / sizeof(*invalid); ++i) {
    CHECK(tuning(&invalid[i], sizeof(tune)) == -ENOTSUP);
    pending();
    CHECK(!tuning(&tune, sizeof(tune)));
  }
  uint32_t truncated[] = {0, 4, 16, SHENG_SPATIAL_PARAM_TUNING};
  CHECK(status(EFFECT_CMD_SET_PARAM, truncated, sizeof(truncated)) == -EINVAL);
  pending();
  CHECK(!tuning(&tune, sizeof(tune)));
  CHECK(tuning(&tune, 12) == -EINVAL);
  pending();
  CHECK(!tuning(&tune, sizeof(tune)));
  CHECK(route(AUDIO_DEVICE_OUT_SPEAKER | AUDIO_DEVICE_OUT_WIRED_HEADPHONE) ==
        -ENOTSUP);
  CHECK(tuning(&tune, sizeof(tune)) == -ENOTSUP);
  CHECK(!route(AUDIO_DEVICE_OUT_SPEAKER));
  pending();
  CHECK(!tuning(&tune, sizeof(tune)));
  CHECK(!tracks((uint32_t[]){3, track, 3}, 3));
  query(SPATIALIZER_PARAM_LEVEL, (uint8_t[]){1}, 1);
  CHECK(tracks(NULL, 0) == -EINVAL);
  pending();
  CHECK(tracks((uint32_t[]){0, 0xc0000000}, 2) == -ENOTSUP);
  pending();
  uint32_t malformed[] = {0, 4, 8, SPATIALIZER_PARAM_INPUT_CHANNEL_MASK, 3};
  CHECK(status(EFFECT_CMD_SET_PARAM, malformed, sizeof(malformed)) == -EINVAL);
  CHECK(!tracks((uint32_t[]){3, 0x3f, 0x2d63f}, 3));
  CHECK(snapshot().requested_max == 12 && snapshot().stream_cap == width);
  CHECK(tracks((uint32_t[]){1}, 1) == -ENOTSUP);
  pending();
  CHECK(!tracks((uint32_t[]){3, 3}, 2));
  CHECK(snapshot().requested_max == 2 && snapshot().stream_cap == 2);
  CHECK(!tracks((uint32_t[]){3, track, 3}, 3));
  CHECK(!(*h)->command(h, EFFECT_CMD_RESET, 0, NULL, NULL, NULL));
  query(SPATIALIZER_PARAM_LEVEL, (uint8_t[]){1}, 1);
  uint64_t previousInstance = snapshot().instance_id;
  // Reattach creates a new instance, even when the output handle is reused.
  CHECK(!lib->release_effect(h));
  CHECK(!lib->create_effect(&uuid, AUDIO_SESSION_OUTPUT_STAGE, 1, &h));
  CHECK(!status(EFFECT_CMD_INIT, NULL, 0));
  CHECK(!status(EFFECT_CMD_SET_CONFIG, &cfg, sizeof(cfg)));
  CHECK(!route(AUDIO_DEVICE_OUT_SPEAKER));
  CHECK(!tracks((uint32_t[]){3, track}, 2));
  if (add) {
    CHECK(!level(1));
    CHECK(!tuning(&tune, sizeof(tune)));
    pending();
    CHECK(!status(EFFECT_CMD_ENABLE, NULL, 0));
  } else if (inplace) {
    CHECK(!tuning(&tune, sizeof(tune)));
    CHECK(!status(EFFECT_CMD_ENABLE, NULL, 0));
    pending();
    CHECK(!level(1));
  } else {
    CHECK(!status(EFFECT_CMD_ENABLE, NULL, 0));
    CHECK(!level(1));
    pending();
    CHECK(!tuning(&tune, sizeof(tune)));
  }
  query(SPATIALIZER_PARAM_LEVEL, (uint8_t[]){1}, 1);
  struct sheng_spatial_status start = snapshot();
  CHECK(set_mode(dry) == -ESTALE);
  CHECK(start.instance_id != previousInstance && start.wet_frames == 0 &&
        start.input_signal_callbacks == 0 &&
        start.output_signal_callbacks == 0);
  diag = diagnostics();
  CHECK(diag.state_flags == 15 && diag.output_device_count == 1 &&
        diag.output_device == AUDIO_DEVICE_OUT_SPEAKER && !diag.tuning_status &&
        diag.tuning_count == 1);
  CHECK(start.flags == SHENG_STATUS_ACTIVE && start.mixer_mask == mask &&
        start.mixer_width == width && start.requested_max == request &&
        start.stream_cap == (request < width ? request : width));
  CHECK(start.bank == tune.bank && start.index == tune.index &&
        start.db == tune.db && start.device == AUDIO_DEVICE_OUT_SPEAKER);
  CHECK((*h)->process(h, NULL, NULL) == -EINVAL);
  CHECK(!snapshot().wet_frames && snapshot().last_process_error == -EINVAL);
  size_t frames = 480 * (width + 10), total = frames + 480;
  float *input = calloc(frames * width, sizeof(float)),
        *reference = calloc(total * 2, sizeof(float));
  CHECK(input && reference);
  FILE *f = fopen(argv[2], "rb");
  CHECK(f && fread(reference + 960, 8, frames, f) == frames && fgetc(f) == EOF);
  fclose(f);
  unsigned rng = 0x49623;
  const float edges[] = {
      1,          -1,          1.25f, -1.25f, 0x1.fffffep-1f, -0x1.fffffep-1f,
      0x1.8p-31f, -0x1.8p-31f, 0.f,   -0.f};
  for (size_t i = 0; i < frames * width; i++) {
    unsigned ch = i % width, frame = i / width % 480, block = i / (width * 480);
    rng = rng * 1664525u + 1013904223u;
    float v = ((int)(rng >> 8) - 8388608) / 16777216.f;
    if (!block || block >= width + 5 || (block <= width && ch != block - 1))
      v = 0;
    else if (block == width + 2)
      v = edges[(ch + frame) % 10];
    input[i] = mask == 0x3f && request == 2 && ch >= 2 ? 0.f : v;
  }
  const unsigned chunks[] = {17, 463, 721, 103, 97};
  size_t pos = 0, step = 0;
  unsigned inputObservations = 0, outputObservations = 0;
  float buf[721 * 12], dest[721 * 2];
  while (pos < total) {
    if (step == 5)
      CHECK(!tracks((uint32_t[]){0x80000003, 0x40000000u | request}, 2));
    if (step == 7)
      CHECK(!status(EFFECT_CMD_SET_CONFIG, &cfg, sizeof(cfg)));
    if (step == 4)
      CHECK(!tuning(&tune, sizeof(tune)));
    if (pos == frames) {
      CHECK(!level(0));
      CHECK(!status(EFFECT_CMD_DISABLE, NULL, 0));
    }
    size_t n = chunks[step++ % 5], limit = pos < frames ? frames : total;
    if (n > limit - pos)
      n = limit - pos;
    if (pos < frames) {
      size_t window = n < 480 ? n : 480;
      size_t offsets[] = {0, window / 2, window - 1};
      int inputSeen = 0, outputSeen = 0;
      for (unsigned sample = 0; sample < 3; sample++) {
        size_t frame = pos + offsets[sample];
        for (unsigned ch = 0; ch < start.stream_cap; ch++)
          inputSeen |= input[frame * width + ch] != 0.f;
        outputSeen |=
            reference[frame * 2] != 0.f || reference[frame * 2 + 1] != 0.f;
      }
      inputObservations += inputSeen;
      outputObservations += outputSeen;
    }
    if (pos < frames)
      memcpy(buf, input + pos * width, n * width * sizeof(float));
    float *out = inplace ? buf : dest;
    if (add)
      for (size_t i = 0; i < 2 * n; i++)
        out[i] = 0.25f;
    audio_buffer_t a = {.frameCount = n, .f32 = buf},
                   b = {.frameCount = n, .f32 = out};
    CHECK(!(*h)->process(h, &a, &b));
    for (size_t i = 0; i < 2 * n; i++) {
      float expected = reference[pos * 2 + i];
      if (add)
        expected += 0.25f;
      CHECK(!memcmp(out + i, &expected, sizeof(float)));
    }
    if (!pos)
      CHECK(
          !snapshot().output_signal_callbacks); // Even ACCUMULATE has dry 0.25.
    pos += n;
  }
  audio_buffer_t a = {.frameCount = 1, .f32 = buf},
                 b = {.frameCount = 1, .f32 = dest};
  CHECK((*h)->process(h, &a, &b) == -ENODATA);
  CHECK(!status(EFFECT_CMD_ENABLE, NULL, 0));
  CHECK(!level(1));
  pending();
  CHECK(!tracks(&track, 1));
  query(SPATIALIZER_PARAM_LEVEL, (uint8_t[]){1}, 1);
  CHECK(route(AUDIO_DEVICE_OUT_BLUETOOTH_A2DP_SPEAKER) == -ENOTSUP);
  pending(); // During route teardown only the neutral mix is permitted.
  struct sheng_spatial_status end = snapshot();
  CHECK(end.instance_id == start.instance_id && end.wet_frames == frames &&
        inputObservations > 0 &&
        end.input_signal_callbacks == inputObservations &&
        end.output_signal_callbacks == outputObservations);
  CHECK(!end.stream_cap && !end.flags && end.last_control_error == -ENOTSUP &&
        end.last_process_error == -EINVAL);
  free(input);
  free(reference);
  CHECK(!lib->release_effect(h));
  fprintf(stderr,
          "Verified PCM and released instance; closing library handle\n");
  CHECK(!dlclose(so));
  printf("PASS mask=%#x mode=%s frames=%zu buffered=480 cap=%u index=%u "
         "db=%.9g bank=%u\n",
         mask, argv[4], frames, request, tune.index, tune.db, tune.bank);
  return 0;
}
