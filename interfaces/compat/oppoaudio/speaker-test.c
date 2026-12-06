// Exercise the exported legacy library, using the stock stereo replay as
// oracle.
#include <dlfcn.h>
#include <hardware/audio_effect.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define CHECK(x)                                                               \
  do {                                                                         \
    if (!(x)) {                                                                \
      fprintf(stderr, "%d: %s\n", __LINE__, #x);                               \
      exit(1);                                                                 \
    }                                                                          \
  } while (0)
static const effect_uuid_t uuid = {
    0x4a61ce36, 0x301b, 0x45e6, 0x92a2, {0x96, 0x05, 0x3c, 0x60, 0x92, 0x5f}};
struct packet {
  int32_t status;
  uint32_t psize, vsize;
  int32_t key, value;
};
_Static_assert(sizeof(struct packet) == sizeof(effect_param_t) + 8,
               "parameter layout");
static int status(effect_handle_t h, uint32_t cmd) {
  int32_t result = 123;
  uint32_t cap = sizeof(result);
  CHECK(!(*h)->command(h, cmd, 0, NULL, &cap, &result) && cap == 4);
  return result;
}
static int set(effect_handle_t h, int key, int level) {
  struct packet p = {0, 4, 4, key, level};
  int32_t result = 123;
  uint32_t cap = 4;
  CHECK(!(*h)->command(h, EFFECT_CMD_SET_PARAM, sizeof(p), &p, &cap, &result) &&
        cap == 4);
  return result;
}
static int get(effect_handle_t h) {
  struct packet p = {0, 4, 4, 0, -77};
  uint32_t cap = sizeof(p);
  CHECK(!(*h)->command(h, EFFECT_CMD_GET_PARAM, sizeof(p) - 4, &p, &cap, &p));
  CHECK(p.key == 0 && p.psize == 4 && cap == sizeof(p) - 4 + p.vsize);
  CHECK(p.vsize == (p.status ? 0u : 4u));
  return p.status ? p.status : p.value;
}
static void stream(effect_handle_t h, FILE *output, const char *path,
                   int level) {
  FILE *input = fopen(path, "rb");
  CHECK(input);
  int32_t data[2 * 677];
  audio_buffer_t buf = {.s32 = data};
  size_t n;
  while ((n = fread(data, 8, 677, input))) {
    buf.frameCount = n;
    CHECK(!(*h)->process(h, &buf, &buf));
    CHECK(fwrite(data, 8, n, output) == n);
    CHECK(!set(h, 0,
               level)); // setting the same level must preserve filter history
  }
  CHECK(!ferror(input) && !fclose(input));
}
int main(int argc, char **argv) {
  CHECK(argc == 3 || argc == 4);
  void *so = dlopen(argv[1], RTLD_NOW);
  CHECK(so);
  audio_effect_library_t *lib = dlsym(so, AUDIO_EFFECT_LIBRARY_INFO_SYM_AS_STR);
  CHECK(lib);
  effect_descriptor_t desc;
  CHECK(!lib->get_descriptor(&uuid, &desc));
  CHECK(!memcmp(&desc.uuid, &uuid, sizeof(uuid)));
  effect_handle_t h;
  CHECK(!lib->create_effect(&uuid, 0, 0, &h));
  CHECK(!status(h, EFFECT_CMD_INIT) && get(h) == -ENODATA &&
        status(h, EFFECT_CMD_ENABLE) == -EINVAL);
  CHECK(set(h, 1, 3) == -EINVAL && set(h, 0, 0) == -EINVAL &&
        set(h, 0, 6) == -EINVAL);
  struct packet p = {0, 4, 4, 0, 2};
  uint32_t cap = sizeof(p);
  CHECK((*h)->command(h, EFFECT_CMD_SET_PARAM, sizeof(p) - 1, &p, &cap, &p) ==
        -EINVAL);
  CHECK(get(h) == -ENODATA);
  CHECK(!set(h, 0, 1) && !status(h, EFFECT_CMD_ENABLE));
  if (argc == 4) { // fixture omits level 5
    CHECK(set(h, 0, 5) < 0 && get(h) == 1);
    CHECK(!status(h, EFFECT_CMD_DISABLE) && !set(h, 0, 5) &&
          status(h, EFFECT_CMD_ENABLE) < 0);
  } else {
    FILE *out = fopen("sequence.pcm", "wb");
    CHECK(out);
    for (int level = 1; level <= 5; level++) {
      CHECK(!set(h, 0, level) && get(h) == level);
      CHECK(set(h, 0, 6) == -EINVAL && get(h) == level);
      stream(h, out, argv[2], level);
    }
    CHECK(!status(h, EFFECT_CMD_DISABLE));
    int32_t tail[960] = {0};
    audio_buffer_t buf = {.s32 = tail, .frameCount = 480};
    CHECK(!(*h)->process(h, &buf, &buf));
    CHECK(fwrite(tail, 8, 480, out) == 480 && !fclose(out));
    CHECK((*h)->process(h, &buf, &buf) == -ENODATA);
    CHECK(!status(h, EFFECT_CMD_ENABLE) && get(h) == 5);
  }
  CHECK(!status(h, EFFECT_CMD_INIT) && get(h) == -ENODATA &&
        status(h, EFFECT_CMD_ENABLE) == -EINVAL);
  CHECK(!lib->release_effect(h));
  CHECK(!dlclose(so));
  return 0;
}
