// Offline AELI client. Invoke via the Android dynamic linker.
#include <assert.h>
#include <dlfcn.h>
#include <errno.h>
#include <hardware/audio_effect.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

static const effect_uuid_t uuid = {
    0x20cc2639, 0xf52a, 0x44e0, 0x916b, {0x7b, 0xee, 0xad, 0x83, 0x9d, 0x54}};
static void cmd(effect_handle_t h, uint32_t op, size_t size, void *data) {
  uint32_t cap = 4;
  int status = -1;
  assert((*h)->command(h, op, size, data, &cap, &status) == 0 && status == 0);
}
static long long ns(void) {
  struct timespec ts;
  clock_gettime(CLOCK_MONOTONIC, &ts);
  return ts.tv_sec * 1000000000LL + ts.tv_nsec;
}
// Cross-check both AOSP command layouts, unaligned buffers, in-place reply,
// and a guard byte on each side under the Android ABI.
static int ready(effect_handle_t h) {
  int32_t request[] = {0, 4, 4, 0, 0};
  _Alignas(4) unsigned char bytes[22];
  memset(bytes, 0xa5, sizeof(bytes));
  memcpy(bytes + 1, request, sizeof(request));
  uint32_t cap = 20;
  assert(
      !(*h)->command(h, EFFECT_CMD_GET_PARAM, 20, bytes + 1, &cap, bytes + 1));
  memcpy(request, bytes + 1, sizeof(request));
  assert(cap == 20 && bytes[0] == 0xa5 && bytes[21] == 0xa5 && !request[0] &&
         request[1] == 4 && request[2] == 4 && request[3] == 0 &&
         (unsigned)request[4] <= 1);
  return request[4];
}
static uint64_t wet_count(effect_handle_t h) {
  uint32_t req[6] = {0, 4, 8, 1, 0, 0}, reply[7];
  memset(reply, 0xa5, sizeof(reply));
  uint32_t cap = sizeof(reply);
  assert(
      !(*h)->command(h, EFFECT_CMD_GET_PARAM, sizeof(req), req, &cap, reply));
  assert(cap == 24 && !reply[0] && reply[1] == 4 && reply[2] == 8 &&
         reply[3] == 1 && reply[6] == 0xa5a5a5a5);
  return ((uint64_t)reply[5] << 32) | reply[4];
}
static void check_wire(effect_handle_t h) {
  uint32_t request[] = {0, 4, 4, 0, 1}, reply[6], cap;
  // Native (key only) and HIDL (reserved value), including a larger value
  // capacity.
  for (unsigned n = 0; n < 4; ++n) {
    uint32_t wide[] = {0, 4, 8, 0, 0, 0};
    cap = sizeof(reply);
    memset(reply, 0xff, sizeof(reply));
    assert(!(*h)->command(h, EFFECT_CMD_GET_PARAM,
                          (n & 1) ? 16 : ((n & 2) ? 24 : 20),
                          (n & 2) ? wide : request, &cap, reply));
    assert(cap == 20 && !reply[0] && reply[1] == 4 && reply[2] == 4 &&
           !reply[3] && !reply[4] && reply[5] == UINT32_MAX);
  }
  const uint32_t bad[][4] = {{15, 4, 4, 20}, {17, 4, 4, 20},
                             {16, 3, 4, 20}, {16, UINT32_MAX, 4, 20},
                             {16, 4, 3, 20}, {16, 4, UINT32_MAX, 20},
                             {16, 4, 4, 19}, {20, 4, 8, 20}};
  for (size_t i = 0; i < sizeof(bad) / sizeof(*bad); ++i) {
    cap = bad[i][3];
    request[1] = bad[i][1];
    request[2] = bad[i][2];
    memset(reply, 0xa5, sizeof(reply));
    uint32_t guard[6];
    memcpy(guard, reply, sizeof(guard));
    assert((*h)->command(h, EFFECT_CMD_GET_PARAM, bad[i][0], request, &cap,
                         reply) == -EINVAL);
    assert(cap == bad[i][3] && !memcmp(guard, reply, sizeof(guard)));
  }
  cap = 20;
  request[1] = request[2] = 4;
  request[3] = 1;
  assert((*h)->command(h, EFFECT_CMD_GET_PARAM, 16, request, &cap, reply) ==
         -EINVAL);
  request[2] = 8;
  cap = 23;
  assert((*h)->command(h, EFFECT_CMD_GET_PARAM, 16, request, &cap, reply) ==
         -EINVAL);
  cap = 24;
  assert(!(*h)->command(h, EFFECT_CMD_GET_PARAM, 16, request, &cap, reply));
  assert(cap == 24 && !reply[4] && !reply[5] && !wet_count(h));
  cap = 20;
  request[2] = 4;
  request[3] = 2;
  assert(!(*h)->command(h, EFFECT_CMD_GET_PARAM, 16, request, &cap, reply));
  assert(cap == 16 && (int32_t)reply[0] == -EINVAL && !reply[2] &&
         reply[3] == 2);
  request[3] = 0;
  cap = 4;
  assert((*h)->command(h, EFFECT_CMD_SET_PARAM, 20, request, &cap, reply) ==
         -EINVAL);
  assert(!ready(h));
}
static effect_config_t get_config(effect_handle_t h) {
  effect_config_t cfg;
  uint32_t cap = sizeof(cfg);
  assert(!(*h)->command(h, EFFECT_CMD_GET_CONFIG, 0, NULL, &cap, &cfg));
  assert(cap == sizeof(cfg));
  return cfg;
}
static int set_config_status(effect_handle_t h, const effect_config_t *cfg) {
  uint32_t cap = sizeof(int32_t);
  int32_t status = -999;
  assert(!(*h)->command(h, EFFECT_CMD_SET_CONFIG, sizeof(*cfg),
                        (void *)cfg, &cap, &status));
  assert(cap == sizeof(status));
  return status;
}
static void malformed_live_config(effect_handle_t h) {
  effect_config_t before = get_config(h);
  uint64_t count = wet_count(h);
  assert(ready(h) && count > 0);
  for (int i = 0; i < 7; ++i) {
    effect_config_t bad = before;
    // This valid input edit must also roll back when output validation fails.
    bad.inputCfg.buffer.frameCount = 17;
    switch (i) {
      case 0: bad.outputCfg.format = AUDIO_FORMAT_PCM_16_BIT; break;
      case 1: bad.outputCfg.samplingRate = 44100; break;
      case 2: bad.outputCfg.channels = AUDIO_CHANNEL_OUT_MONO; break;
      case 3: bad.outputCfg.accessMode = EFFECT_BUFFER_ACCESS_READ; break;
      case 4: bad.outputCfg.mask |= 0x8000; break;
      case 5: bad.outputCfg.buffer.raw = (void *)(uintptr_t)1; break;
      case 6: bad.outputCfg.buffer.frameCount = SIZE_MAX; break;
    }
    assert(set_config_status(h, &bad) == -EINVAL);
    effect_config_t after = get_config(h);
    assert(!memcmp(&before, &after, sizeof(before)));
    assert(ready(h) && wet_count(h) == count);
  }
}
static void marker(const char *name) {
  FILE *f = fopen(name, "w");
  assert(f && !fclose(f));
}
static void await_value(effect_handle_t h, int value) {
  long long end = ns() + 5000000000LL;
  while (ready(h) != value) {
    assert(ns() < end);
    usleep(1000);
  }
}
// Do not submit any audio in this case. The worker must observe idle EOF.
static void idle_disconnect(effect_handle_t h, audio_effect_library_t *lib) {
  effect_handle_t second;
  assert(!lib->create_effect(&uuid, 18, 3, &second));
  cmd(h, EFFECT_CMD_ENABLE, 0, NULL);
  for (int i = 0; i < 2; ++i) {
    const char *half = i ? "second-half" : "first-half";
    long long end = ns() + 5000000000LL;
    while (access(half, F_OK)) {
      assert(!ready(h) && ns() < end);
      usleep(1000);
    }
    assert(!ready(h));
    marker(i ? "second-finish" : "first-finish");
    await_value(h, 1);
    assert(!ready(second) && !wet_count(second) && !wet_count(h));
    if (!i) {
      marker("close-idle");
      await_value(h, 0);
    }
  }
  uint32_t route = AUDIO_DEVICE_OUT_WIRED_HEADPHONE;
  cmd(h, EFFECT_CMD_SET_DEVICE, 4, &route);
  assert(!ready(h));
  cmd(h, EFFECT_CMD_DISABLE, 0, NULL);
  assert(!lib->release_effect(second));
}
// Observe existing mappings only. RTLD_NOLOAD never pulls a library in.
static void check_direct_mapping(bool expected) {
  const char *names[] = {"libsheng_histen_direct.so", "libhisten_z.so"};
  for (size_t i = 0; i < sizeof(names) / sizeof(*names); ++i) {
    void *handle = dlopen(names[i], RTLD_NOW | RTLD_NOLOAD);
    fprintf(stderr, "mapped %s=%d\n", names[i], !!handle);
    assert(!!handle == expected);
    if (handle)
      assert(!dlclose(handle));
  }
}

int main(int argc, char **argv) {
  assert(argc == 4 && getuid() == 65534 && geteuid() == 65534);
  const char *mode = argv[3];
  bool add = !strcmp(mode, "alias"), ragged = add || !strcmp(mode, "ragged");
  bool paced = !strncmp(mode, "period", 6);
  size_t quantum = paced ? strtoul(mode + 6, NULL, 10) : 240;
  assert(quantum == 240 || quantum == 960 || quantum == 1920);
  bool overload = !strcmp(mode, "overflow");
  void *so = dlopen(argv[1], RTLD_NOW);
  if (!so) {
    fprintf(stderr, "%s\n", dlerror());
    return 1;
  }
  audio_effect_library_t *lib = dlsym(so, "AELI");
  effect_descriptor_t desc;
  assert(lib && lib->tag == AUDIO_EFFECT_LIBRARY_TAG &&
         !lib->get_descriptor(&uuid, &desc));
  assert(!memcmp(&desc.uuid, &uuid, sizeof(uuid)));
  effect_handle_t h;
  assert(!lib->create_effect(&uuid, 17, 3, &h));
  assert(!(*h)->get_descriptor(h, &desc));
  check_wire(h);
  cmd(h, EFFECT_CMD_INIT, 0, NULL);
  uint32_t route = !strcmp(mode, "headphones")
                       ? AUDIO_DEVICE_OUT_WIRED_HEADPHONE
                       : AUDIO_DEVICE_OUT_SPEAKER;
  cmd(h, EFFECT_CMD_SET_DEVICE, 4, &route);
  if (!strcmp(mode, "idle-close")) {
    idle_disconnect(h, lib);
    assert(!lib->release_effect(h));
    assert(!dlclose(so));
    return 0;
  }
  effect_config_t cfg;
  uint32_t cap = sizeof(cfg);
  assert(!(*h)->command(h, EFFECT_CMD_GET_CONFIG, 0, NULL, &cap, &cfg));
  cfg.outputCfg.accessMode = EFFECT_BUFFER_ACCESS_WRITE;
  cmd(h, EFFECT_CMD_SET_CONFIG, sizeof(cfg), &cfg);
  assert(!(*h)->command(h, EFFECT_CMD_RESET, 0, NULL, NULL, NULL));
  FILE *input = fopen(argv[2], "rb"), *output = fopen("output.f32", "wb"),
       *timing = fopen("callbacks.csv", "w");
  assert(input && output && timing);
  bool check_late = getenv("HISTEN_CHECK_LATE") != NULL;
  if (check_late)
    check_direct_mapping(false);
  long long start = ns();
  cmd(h, EFFECT_CMD_ENABLE, 0, NULL);
  fprintf(stderr, "enable_ns=%lld\n", ns() - start);
  if (paced || !strcmp(mode, "silence"))
    await_value(h, 1);
  else if (!strcmp(mode, "fixed") || ragged || overload)
    usleep(850000);
  bool test_config = (paced && quantum == 1920) || add;
  if (test_config) {
    assert(ready(h));
    // AudioFlinger repeats SET_CONFIG after enabling, before first process.
    cfg.inputCfg.buffer.frameCount = cfg.outputCfg.buffer.frameCount = quantum;
    cfg.outputCfg.accessMode = add ? EFFECT_BUFFER_ACCESS_ACCUMULATE : EFFECT_BUFFER_ACCESS_WRITE;
    assert(!set_config_status(h, &cfg));
    assert(!set_config_status(h, &cfg));
    assert(ready(h) && !wet_count(h));
  }
  if (check_late)
    check_direct_mapping(true);
  const size_t lengths[] = {1, 479, 37, 95, 661, 167};
  float in[3840], out[3840];
  FILE *counts = fopen("counts.csv", "w");
  assert(counts);
  uint64_t previous = 0;
  long long origin = ns();
  int last_ready = -1;
  size_t index = 0, position = 0;
  bool tested_live = false;
  for (int drain = 0; drain <= 1; ++drain) {
    size_t todo = quantum >= 960 ? quantum + 960 : 960;
    for (;;) {
      size_t n = ragged ? lengths[index++ % 6] : quantum;
      if (drain) {
        if (!todo)
          break;
        if (todo < n)
          n = todo;
        todo -= n;
        memset(in, 0, 8 * n);
      } else {
        n = fread(in, 8, n, input);
        if (!n)
          break;
      }
      audio_buffer_t a = {.f32 = in, .frameCount = n},
                     b = {.f32 = (add || paced) ? in : out, .frameCount = n};
      int value = ready(h);
      if (value != last_ready)
        fprintf(stderr, "ready=%d at_frame=%zu\n", value, position);
      last_ready = value;
      bool use_configured = test_config && !tested_live && previous && !drain;
      if (use_configured) {
        effect_config_t next = cfg;
        next.inputCfg.buffer = a;
        next.outputCfg.buffer = b;
        if (!add) {
          // Live WRITE -> ACCUMULATE on a separate zeroed destination. The
          // ragged alias case also checks the nonzero in-place accumulation.
          memset(out, 0, n * 2 * sizeof(float));
          b.f32 = out;
          next.outputCfg.buffer = b;
          next.outputCfg.accessMode = EFFECT_BUFFER_ACCESS_ACCUMULATE;
        }
        assert(!set_config_status(h, &next));
        malformed_live_config(h);
        assert(wet_count(h) == previous);
        fprintf(stderr, "live_reconfig frame=%zu frames=%zu wet=%llu\n",
                position, n, (unsigned long long)previous);
      }
      long long t = ns();
      assert(!(*h)->process(h, use_configured ? NULL : &a, use_configured ? NULL : &b));
      fprintf(timing, "%zu,%zu,%lld\n", position, n, ns() - t);
      if (use_configured) {
        assert(!set_config_status(h, &cfg));
        tested_live = true;
      }
      uint64_t actual = wet_count(h);
      assert(actual >= previous);
      previous = actual;
      fprintf(counts, "%zu,%zu,%llu,%lld\n", position, n,
              (unsigned long long)actual, t - origin);
      assert(fwrite(b.raw, 8, n, output) == n);
      position += n;
      if (paced) {
        long long deadline =
            origin + (long long)position * 1000000000LL / 48000;
        struct timespec target = {.tv_sec = deadline / 1000000000LL,
                                  .tv_nsec = deadline % 1000000000LL};
        int rc;
        do {
          rc = clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &target, NULL);
        } while (rc == EINTR);
        assert(!rc);
      } else if (!(overload && position >= 240 * 240 && position < 240 * 295))
        usleep(n * 1000000UL / 48000);
    }
    if (!drain) {
      cmd(h, EFFECT_CMD_DISABLE, 0, NULL);
      assert(!ready(h));
      if (route != AUDIO_DEVICE_OUT_SPEAKER)
        break;
    }
  }
  assert(!test_config || tested_live);
  assert((*h)->process(h, NULL, NULL) == -ENODATA);
  assert(wet_count(h) == previous);
  if (paced) {
    assert(previous > 0);
    if (quantum == 1920)
      cmd(h, EFFECT_CMD_ENABLE, 0, NULL);
    else if (quantum == 960)
      assert(!(*h)->command(h, EFFECT_CMD_RESET, 0, NULL, NULL, NULL));
    else {
      uint32_t hp = AUDIO_DEVICE_OUT_WIRED_HEADPHONE;
      cmd(h, EFFECT_CMD_SET_DEVICE, 4, &hp);
    }
    assert(!wet_count(h));
    if (check_late && quantum == 1920) {
      await_value(h, 1);
      check_direct_mapping(true);
    }
  }
  assert(!fclose(counts));
  assert(!lib->release_effect(h));
  assert(!fclose(output) && !fclose(input) && !fclose(timing));
  assert(!dlclose(so));
  return 0;
}