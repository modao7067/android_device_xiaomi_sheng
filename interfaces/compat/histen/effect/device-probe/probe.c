// Standalone shell probe. Sends synthetic PCM through a private AELI instance.
#include <dlfcn.h>
#include <errno.h>
#include <hardware/audio_effect.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

static const effect_uuid_t uuid = {
    0x20cc2639, 0xf52a, 0x44e0, 0x916b, {0x7b, 0xee, 0xad, 0x83, 0x9d, 0x54}};
struct row {
  int64_t late, run;
  uint64_t ready, wet;
};
static int64_t now(void) {
  struct timespec t;
  clock_gettime(CLOCK_MONOTONIC, &t);
  return t.tv_sec * 1000000000LL + t.tv_nsec;
}
static int command(effect_handle_t h, uint32_t op, uint32_t len, void *data) {
  uint32_t cap = 4;
  int status = -EINVAL;
  int rc = (*h)->command(h, op, len, data, &cap, &status);
  return rc ? rc : cap == 4 ? status : -EPROTO;
}
static int read_key(effect_handle_t h, uint32_t key, uint64_t *value) {
  uint32_t bytes = key == 0 ? 4 : 8, req[] = {0, 4, bytes, key}, reply[6] = {0},
           cap = sizeof(reply);
  int rc =
      (*h)->command(h, EFFECT_CMD_GET_PARAM, sizeof(req), req, &cap, reply);
  if (rc)
    return rc;
  if (cap != 16 + bytes || reply[0] || reply[1] != 4 || reply[2] != bytes ||
      reply[3] != key)
    return -EPROTO;
  *value = ((uint64_t)reply[5] << 32) | reply[4];
  return key == 0 && *value > 1 ? -EPROTO : 0;
}
static int configure(effect_handle_t h) {
  uint32_t route = AUDIO_DEVICE_OUT_SPEAKER;
  effect_config_t cfg = {0};
  cfg.inputCfg = (buffer_config_t){.samplingRate = 48000,
                                   .channels = AUDIO_CHANNEL_OUT_STEREO,
                                   .format = AUDIO_FORMAT_PCM_FLOAT,
                                   .accessMode = EFFECT_BUFFER_ACCESS_READ,
                                   .mask = EFFECT_CONFIG_ALL};
  cfg.outputCfg = cfg.inputCfg;
  cfg.outputCfg.accessMode = EFFECT_BUFFER_ACCESS_WRITE;
  int rc = command(h, EFFECT_CMD_INIT, 0, NULL);
  if (!rc)
    rc = command(h, EFFECT_CMD_SET_CONFIG, sizeof(cfg), &cfg);
  if (!rc)
    rc = command(h, EFFECT_CMD_SET_DEVICE, sizeof(route), &route);
  if (!rc)
    rc = command(h, EFFECT_CMD_ENABLE, 0, NULL);
  return rc;
}
static int run(effect_handle_t h, unsigned frames, unsigned seconds) {
  size_t calls = seconds * 48000u / frames;
  struct row *rows = calloc(calls, sizeof(*rows));
  if (!rows)
    return -ENOMEM;
  int rc = configure(h);
  if (rc) {
    free(rows);
    return rc;
  }
  float pcm[3840];
  audio_buffer_t buf = {.frameCount = frames, .f32 = pcm};
  uint32_t noise = 1;
  int64_t period = (int64_t)frames * 1000000000 / 48000;
  int64_t origin = now();
  size_t i = 0, hot = 0, complete = 0, miss = 0;
  uint64_t prev = 0;
  for (; i < calls; ++i) {
    for (unsigned j = 0; j < frames * 2; ++j) {
      noise = noise * 1664525u + 1013904223u;
      pcm[j] = ((int)(noise >> 16) - 32768) / 262144.0f;
    }
    int64_t scheduled = origin + (int64_t)i * period;
    struct timespec target = {.tv_sec = scheduled / 1000000000,
                              .tv_nsec = scheduled % 1000000000};
    int err;
    do {
      err = clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &target, NULL);
    } while (err == EINTR);
    if (err) {
      rc = -err;
      break;
    }
    int64_t start = now();
    rc = (*h)->process(h, &buf, &buf);
    int64_t end = now();
    if (!rc)
      rc = read_key(h, 0, &rows[i].ready);
    if (!rc)
      rc = read_key(h, 1, &rows[i].wet);
    if (rc)
      break;
    rows[i].late = start - scheduled;
    rows[i].run = end - start;
    if (end > scheduled + period)
      ++miss;
    // Measure a fixed window, including offline intervals. Never discard a late
    // reply.
    if ((int64_t)i * period >= 1000000000) {
      ++hot;
      if (rows[i].ready && rows[i].wet >= prev &&
          rows[i].wet - prev == frames / 240)
        ++complete;
    }
    prev = rows[i].wet;
  }
  int stop = command(h, EFFECT_CMD_DISABLE, 0, NULL);
  if (!rc)
    rc = stop;
  // Allow buffered work to finish on its normal cadence before closing the
  // private connection. Drain calls are excluded from acceptance statistics.
  if (!rc) {
    int drain = 0;
    for (unsigned j = 0; j <= 48000 / frames && !drain; ++j) {
      int64_t when = origin + (int64_t)(calls + j) * period;
      struct timespec target = {.tv_sec = when / 1000000000,
                                .tv_nsec = when % 1000000000};
      int err;
      do {
        err = clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &target, NULL);
      } while (err == EINTR);
      if (err) {
        drain = -err;
        break;
      }
      memset(pcm, 0, frames * 2 * sizeof(float));
      drain = (*h)->process(h, &buf, &buf);
    }
    if (drain != -ENODATA)
      rc = drain ? drain : -ETIMEDOUT;
  }
  puts("callback,frame_count,lateness_ns,process_ns,ready,wet_blocks");
  for (size_t j = 0; j < i; ++j)
    printf("%zu,%u,%" PRId64 ",%" PRId64 ",%" PRIu64 ",%" PRIu64 "\n", j,
           frames, rows[j].late, rows[j].run, rows[j].ready, rows[j].wet);
  fprintf(stderr,
          "frames=%u callbacks=%zu wet_blocks=%" PRIu64
          " after_first_second=%zu complete_wet_callbacks=%zu "
          "missed_deadlines=%zu rc=%d\n",
          frames, i, prev, hot, complete, miss, rc);
  free(rows);
  return rc ? rc : hot && hot == complete && !miss ? 0 : 1;
}
int main(int argc, char **argv) {
  if (argc != 4) {
    fprintf(stderr,
            "usage: %s /absolute/plugin.so 240|960|1920 seconds(2..600)\n",
            argv[0]);
    return 2;
  }
  char *end;
  unsigned long frames = strtoul(argv[2], &end, 10);
  if (*end || (frames != 240 && frames != 960 && frames != 1920))
    return 2;
  unsigned long seconds = strtoul(argv[3], &end, 10);
  if (*end || seconds < 2 || seconds > 600)
    return 2;
  void *so = dlopen(argv[1], RTLD_NOW);
  if (!so) {
    fprintf(stderr, "dlopen: %s\n", dlerror());
    return 2;
  }
  audio_effect_library_t *lib = dlsym(so, "AELI");
  effect_handle_t h = NULL;
  int rc = -EINVAL;
  if (lib && lib->tag == AUDIO_EFFECT_LIBRARY_TAG && lib->create_effect &&
      lib->release_effect) {
    rc = lib->create_effect(&uuid, 0, 21, &h);
    if (!rc) {
      rc = run(h, frames, seconds);
      int release = lib->release_effect(h);
      if (!rc)
        rc = release;
    }
  }
  dlclose(so);
  if (rc < 0)
    fprintf(stderr, "AELI error %d\n", rc);
  return rc == 0 ? 0 : rc == 1 ? 1 : 2;
}