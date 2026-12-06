#include "../mapping/donor_fixture.hpp"
#include "headphones.h"
#include <algorithm>
#include <cerrno>
#include <cmath>
#define CHECK(x)                                                               \
  do {                                                                         \
    if (!(x)) {                                                                \
      fprintf(stderr, "failed line %d: %s\n", __LINE__, #x);                   \
      return 1;                                                                \
    }                                                                          \
  } while (0)
int main(int argc, char **argv) {
  CHECK(argc == 6);
  int route = atoi(argv[1]), mask = atoi(argv[2]), cap = atoi(argv[3]);
  int width = __builtin_popcount((unsigned)mask), samples = width * 480;
  CHECK(valid(mask, 3));
  void *ref = construct_pcm(mask);
  device(ref, route);
  CHECK(!param(ref, 0x100100ba, sizeof(cap), &cap));
  level(ref, 1);
  enable(ref);
  sheng_hp_pcm *hp = nullptr;
  const char *assets = argv[5];
  for (int bad : {0, 2, 4, 8, 0x82, 0x200, 0x20000001})
    CHECK(sheng_hp_open(&hp, assets, bad, 48000, mask, 3, cap) == -ENOTSUP &&
          !hp);
  CHECK(sheng_hp_open(&hp, assets, route, 48000, mask, 3, 0) == -EINVAL && !hp);
  CHECK(sheng_hp_open(&hp, assets, route, 44100, mask, 3, cap) == -EINVAL &&
        !hp);
  CHECK(sheng_hp_open(&hp, assets, route, 48000, mask, 63, cap) == -EINVAL &&
        !hp);
  CHECK(sheng_hp_open(&hp, "/missing-headphone-assets", route, 48000, mask, 3,
                      cap) == -ENOENT &&
        !hp);
  CHECK(!sheng_hp_open(&hp, assets, route, 48000, mask, 3, cap));
  FILE *pcm = fopen(argv[4], "wb");
  CHECK(pcm);
  float input[12 * 480], copy[12 * 480], out[960], expected[960];
  unsigned rng = 0x198001u;
  int nonzero[2] = {}, tail = 0, changed = 0;
  for (int block = 0; block < width + 14; block++) {
    for (int f = 0; f < 480; f++)
      for (int ch = 0; ch < width; ch++) {
        rng = rng * 1664525u + 1013904223u;
        float v = ((int)(rng >> 8) - 8388608) * 0x1p-24f;
        if (block == 0 || block >= width + 7 ||
            (block <= width && ch != block - 1))
          v = 0;
        if (block == width + 4)
          v = ((f + ch) % 3 - 1) * 1.25f;
        input[f * width + ch] = v;
      }
    memcpy(copy, input, samples * sizeof(float));
    if (block == 1) {
      std::fill_n(out, 960, 1.0f);
      CHECK(sheng_hp_process(hp, copy, samples - 1, out, 960) == -EINVAL);
      CHECK(sheng_hp_process(hp, copy, samples, out, 959) == -EINVAL);
      copy[samples - 1] = NAN;
      CHECK(sheng_hp_process(hp, copy, samples, out, 960) == -EINVAL);
      CHECK(std::all_of(out, out + 960, [](float x) { return x == 1.0f; }));
      copy[samples - 1] = input[samples - 1];
    }
    auto s = process(ref, input, expected, samples);
    CHECK(!s.status && s.consumed == samples && s.produced == 960);
    float *actual = block % 2 ? copy : out;
    CHECK(!sheng_hp_process(hp, copy, samples, actual, 960));
    for (int i = 0; i < 960; i++) {
      if (memcmp(actual + i, expected + i, 4)) {
        fprintf(stderr, "mismatch block %d sample %d: actual %a expected %a\n",
                block, i, actual[i], expected[i]);
        return 1;
      }
      CHECK(std::isfinite(actual[i]));
      nonzero[i % 2] += actual[i] != 0;
      if (block == 0)
        CHECK(actual[i] == 0);
      if (block >= width + 7 && actual[i] != 0)
        ++tail;
      changed += actual[i] != input[(i / 2) * width + i % 2];
    }
    CHECK(fwrite(actual, sizeof(float), 960, pcm) == 960);
  }
  CHECK(nonzero[0] && nonzero[1] && tail && changed);
  fprintf(
      stderr,
      "PASS route=%#x mask=%#x cap=%d nonzero L=%d R=%d tail=%d changed=%d\n",
      route, mask, cap, nonzero[0], nonzero[1], tail, changed);
  destroy(ref);
  free(ref);
  CHECK(!sheng_hp_close(&hp) && !hp);
  return fclose(pcm) != 0;
}
