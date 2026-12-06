#include <dlfcn.h>
#include <hardware/audio_effect.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define CHECK(x)                                                               \
  do {                                                                         \
    if (!(x)) {                                                                \
      fprintf(stderr, "line %d: %s\n", __LINE__, #x);                          \
      exit(1);                                                                 \
    }                                                                          \
  } while (0)
static const effect_uuid_t uuid = {
    0xfa3eb8d7, 0xa19d, 0x49d5, 0x9ad4, {0xb4, 0x1d, 0x34, 0xe0, 0x60, 0x72}};
static int status(effect_handle_t h, int cmd, void *data) {
  uint32_t n = sizeof(int);
  int reply = 123;
  CHECK((*h)->command(h, cmd, data ? sizeof(effect_config_t) : 0, data, &n,
                      &reply) == 0 &&
        n == sizeof(reply));
  return reply;
}
static effect_config_t config(effect_handle_t h) {
  effect_config_t c;
  uint32_t size = sizeof(c);
  CHECK(!(*h)->command(h, EFFECT_CMD_GET_CONFIG, 0, NULL, &size, &c) &&
        size == sizeof(c));
  return c;
}
static effect_handle_t instance(audio_effect_library_t *lib) {
  effect_handle_t h = NULL;
  CHECK(!lib->create_effect(&uuid, 19, 2, &h) && h);
  effect_descriptor_t desc;
  CHECK(!(*h)->get_descriptor(h, &desc) &&
        !memcmp(&desc.uuid, &uuid, sizeof(uuid)));
  CHECK(!status(h, EFFECT_CMD_INIT, NULL));
  return h;
}
static void run(audio_effect_library_t *lib, const char *path, const char *dest,
                bool fixed, bool alias) {
  effect_handle_t h = instance(lib);
  effect_config_t cfg = config(h);
  CHECK(!status(h, EFFECT_CMD_SET_CONFIG, &cfg));
  CHECK(!status(h, EFFECT_CMD_ENABLE, NULL));
  FILE *fp = fopen(path, "rb"), *of = fopen(dest, "wb");
  CHECK(fp && of);
  static const size_t split[] = {1, 479, 481, 17, 997, 3, 1439, 88};
  int32_t in[2 * 1439], out[2 * 1439], saved[2 * 1439];
  for (size_t i = 0;; i++) {
    size_t want = fixed ? 480 : split[i % (sizeof(split) / sizeof(split[0]))];
    size_t n = fread(in, 8, want, fp);
    if (!n)
      break;
    memcpy(saved, in, n * 8);
    audio_buffer_t a = {.frameCount = n, .s32 = in},
                   b = {.frameCount = n, .s32 = alias ? in : out};
    CHECK(!(*h)->process(h, &a, &b));
    CHECK(alias || !memcmp(saved, in, n * 8));
    CHECK(fwrite(b.s32, 8, n, of) == n);
  }
  CHECK(!ferror(fp) && !fclose(fp));
  CHECK(!status(h, EFFECT_CMD_DISABLE, NULL));
  memset(in, 0, sizeof(in));
  for (size_t n = 13; n <= 467; n += 454) {
    audio_buffer_t a = {.frameCount = n, .s32 = in},
                   b = {.frameCount = n, .s32 = out};
    CHECK(!(*h)->process(h, &a, &b));
    CHECK(fwrite(out, 8, n, of) == n);
  }
  CHECK((*h)->process(h, NULL, NULL) == -ENODATA);
  CHECK(!fclose(of));
  CHECK(!lib->release_effect(h));
}
typedef struct {
  int32_t samples[960];
  int gets, puts, rc;
} Provider;
static int take(void *cookie, audio_buffer_t *b) {
  Provider *p = cookie;
  p->gets++;
  if (p->rc)
    return p->rc;
  b->frameCount = 480;
  b->s32 = p->samples;
  return 0;
}
static int give(void *cookie, audio_buffer_t *b) {
  Provider *p = cookie;
  CHECK(b->s32 == p->samples);
  p->puts++;
  return 0;
}
static void commands(audio_effect_library_t *lib) {
  effect_handle_t h = instance(lib);
  int reply;
  uint32_t cap = 1;
  CHECK((*h)->command(h, EFFECT_CMD_ENABLE, 0, NULL, &cap, &reply) == -EINVAL);
  effect_config_t cfg = config(h);
  cfg.outputCfg.samplingRate = 44100;
  CHECK(status(h, EFFECT_CMD_SET_CONFIG, &cfg) == -EINVAL);
  CHECK(config(h).outputCfg.samplingRate == 48000);
  Provider p = {0}, q = {0};
  cfg = config(h);
  cfg.inputCfg.bufferProvider = (buffer_provider_t){take, give, &p};
  cfg.outputCfg.bufferProvider = (buffer_provider_t){take, give, &q};
  cfg.outputCfg.accessMode = EFFECT_BUFFER_ACCESS_ACCUMULATE;
  CHECK(!status(h, EFFECT_CMD_SET_CONFIG, &cfg));
  CHECK(!status(h, EFFECT_CMD_ENABLE, NULL));
  CHECK(status(h, EFFECT_CMD_ENABLE, NULL) == -ENOSYS);
  CHECK(status(h, EFFECT_CMD_SET_CONFIG, &cfg) == -EBUSY);
  q.rc = -EIO;
  CHECK((*h)->process(h, NULL, NULL) == -EIO);
  CHECK(p.gets == 1 && p.puts == 1 && q.gets == 1 && !q.puts);
  q.rc = 0;
  for (int i = 0; i < 960; i++) {
    p.samples[i] = (i % 7 - 3) * 10000000;
    q.samples[i] = 73;
  }
  CHECK(!(*h)->process(h, NULL, NULL));
  for (int i = 0; i < 960; i++)
    CHECK(q.samples[i] == 73);
  CHECK(p.gets == 2 && p.puts == 2 && q.gets == 2 && q.puts == 1);
  CHECK(!(*h)->command(h, EFFECT_CMD_RESET, 0, NULL, NULL, NULL));
  audio_buffer_t a = {.frameCount = 479, .s32 = p.samples},
                 b = {.frameCount = 480, .s32 = q.samples};
  CHECK((*h)->process(h, &a, &b) == -EINVAL);
  b.frameCount = 479;
  b.s32 = p.samples + 1;
  CHECK((*h)->process(h, &a, &b) == -EINVAL);
  CHECK(!(*h)->process(h, NULL, NULL));
  for (int i = 0; i < 960; i++)
    CHECK(q.samples[i] == 73);
  CHECK(!lib->release_effect(h));
}
// Use the R2 factory handle for the same float -> S16 negotiation as
// AudioFlinger.
static void replay16(audio_effect_library_t *factory, bool add, bool alias,
                     bool fixed) {
  effect_handle_t h = instance(factory);
  effect_config_t c = config(h);
  c.inputCfg.format = c.outputCfg.format = AUDIO_FORMAT_PCM_FLOAT;
  CHECK(status(h, EFFECT_CMD_SET_CONFIG, &c) == -EINVAL);
  c.inputCfg.format = c.outputCfg.format = AUDIO_FORMAT_PCM_16_BIT;
  c.outputCfg.accessMode =
      add ? EFFECT_BUFFER_ACCESS_ACCUMULATE : EFFECT_BUFFER_ACCESS_WRITE;
  CHECK(!status(h, EFFECT_CMD_SET_CONFIG, &c));
  CHECK(config(h).outputCfg.format == AUDIO_FORMAT_PCM_16_BIT);
  CHECK(!status(h, EFFECT_CMD_ENABLE, NULL));
  FILE *fp = fopen("s16-input.pcm", "rb");
  FILE *output = fopen(fixed   ? "s16-fixed.pcm"
                       : !add  ? "s16-write.pcm"
                       : alias ? "s16-alias-add.pcm"
                               : "s16-add.pcm",
                       "wb");
  CHECK(fp && output);
  int16_t input[2 * 1001], separate[2 * 1001];
  const unsigned parts[] = {1, 637, 19, 1001, 482, 7};
  size_t offset = 0;
  for (unsigned call = 0;; call++) {
    size_t n = fread(input, 4, fixed ? 480 : parts[call % 6], fp);
    if (!n)
      break;
    for (size_t i = 0; i < n * 2; i++)
      separate[i] = i % 2 ? INT16_MIN : INT16_MAX;
    audio_buffer_t a = {.frameCount = n, .s16 = input},
                   b = {.frameCount = n, .s16 = alias ? input : separate};
    CHECK(!(*h)->process(h, &a, &b));
    CHECK(fwrite(b.s16, 4, n, output) == n);
    offset += n;
  }
  CHECK(!ferror(fp) && !fclose(fp) && offset == 11011);
  CHECK(!status(h, EFFECT_CMD_DISABLE, NULL));
  // Drain and cross its end in one callback. Last 521 frames must pass dry.
  for (size_t i = 0; i < 2 * 1001; i++) {
    input[i] = i % 2 ? -712 : 713;
    separate[i] = i % 2 ? INT16_MIN : INT16_MAX;
  }
  audio_buffer_t a = {.frameCount = 1001, .s16 = input},
                 b = {.frameCount = 1001, .s16 = alias ? input : separate};
  CHECK(!(*h)->process(h, &a, &b));
  CHECK(fwrite(b.s16, 4, 1001, output) == 1001);
  CHECK((*h)->process(h, &a, &b) == -ENODATA);
  CHECK(!fclose(output));
  CHECK(!factory->release_effect(h));
}
int main(int argc, char **argv) {
  CHECK(argc == 2 || argc == 3);
  void *so = dlopen(argv[1], RTLD_NOW | RTLD_LOCAL);
  if (!so)
    fprintf(stderr, "%s\n", dlerror());
  CHECK(so);
  if (argc == 3 && !strcmp(argv[2], "factory")) {
    int (*count)(uint32_t *) = dlsym(so, "EffectQueryNumberEffects");
    int (*query)(uint32_t, effect_descriptor_t *) =
        dlsym(so, "EffectQueryEffect");
    audio_effect_library_t factory = {
        .create_effect = dlsym(so, "EffectCreate"),
        .release_effect = dlsym(so, "EffectRelease")};
    CHECK(count && query && factory.create_effect && factory.release_effect);
    uint32_t n = 0;
    effect_descriptor_t d;
    CHECK(!count(&n));
    fprintf(stderr, "R2 factory enumerated %u effects\n", n);
    CHECK(n == 1 && !query(0, &d) && !memcmp(&uuid, &d.uuid, sizeof(uuid)));
    run(&factory, "direct/music-mix-input.pcm", "factory.pcm", false, false);
    replay16(&factory, false, false, true);
    replay16(&factory, false, true, false);
    replay16(&factory, true, false, false);
    replay16(&factory, true, true, false);
    return 0;
  }
  audio_effect_library_t *lib = dlsym(so, AUDIO_EFFECT_LIBRARY_INFO_SYM_AS_STR);
  CHECK(lib && lib->tag == AUDIO_EFFECT_LIBRARY_TAG &&
        lib->version == EFFECT_LIBRARY_API_VERSION_3_0);
  effect_descriptor_t desc;
  CHECK(!lib->get_descriptor(&uuid, &desc));
  CHECK(desc.apiVersion == EFFECT_CONTROL_API_VERSION);
  effect_handle_t h = NULL;
  CHECK(lib->get_descriptor(EFFECT_UUID_NULL, &desc) == -ENOENT);
  CHECK(lib->create_effect(EFFECT_UUID_NULL, 1, 0, &h) == -ENOENT && !h);
  CHECK(lib->release_effect(NULL) == -EINVAL);
  printf("AELI descriptor: %s\n", desc.name);
  if (argc == 3) {
    h = instance(lib);
    int rc = status(h, EFFECT_CMD_ENABLE, NULL);
    CHECK(rc == (!strcmp(argv[2], "no-data") ? -ENOENT : -ENODEV));
    CHECK((*h)->process(h, NULL, NULL) == -ENODATA);
    CHECK(!lib->release_effect(h));
    CHECK(!dlclose(so));
    return 0;
  }
  commands(lib);
  run(lib, "direct/music-mix-input.pcm", "fixed.pcm", true, false);
  run(lib, "direct/music-mix-input.pcm", "ragged.pcm", false, true);
  run(lib, "short.pcm", "partial.pcm", false, false);
  CHECK(!dlclose(so));
  puts("AELI lifecycle, provider leases and replay passed");
  return 0;
}
