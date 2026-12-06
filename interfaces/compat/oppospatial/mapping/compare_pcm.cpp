// Unmodified donor PCM pipeline, including final stereo writeback. No PCM
// symbol interposition.
#include "../speaker_pcm.h"
#include "donor_fixture.hpp"
#include <algorithm>
#include <cerrno>
#include <cmath>

#define CHECK(x)                                                               \
  do {                                                                         \
    if (!(x)) {                                                                \
      fprintf(stderr, "line %d: %s\n", __LINE__, #x);                          \
      return 1;                                                                \
    }                                                                          \
  } while (0)
extern "C" int speaker_param(void *, int, unsigned,
                             void *) asm(O "18setParamforSpeakerEijPv");
static constexpr char assets[] = "/odm/etc/spatializer";

int main(int argc, char **argv) {
  if (argc != 8)
    return 2;
  unsigned mask = strtoul(argv[1], nullptr, 0), cap = atoi(argv[2]);
  unsigned output_mask = strtoul(argv[3], nullptr, 0);
  int index = atoi(argv[4]);
  float db = strtof(argv[5], nullptr);
  int bank = atoi(argv[6]);
  FILE *capture = fopen(argv[7], "wb");
  CHECK(capture);
  sheng_speaker_pcm *pcm = nullptr;
  int rc = sheng_speaker_pcm_open(&pcm, assets, 48000, mask, output_mask, cap,
                                  index, db, bank);
  if (!valid(mask, output_mask)) {
    CHECK(rc == -EINVAL && !pcm);
    return fclose(capture);
  }
  if (rc) {
    CHECK(rc == -EINVAL && !pcm && cap == 0);
    return fclose(capture);
  }
  void *ctx = construct_pcm(mask);
  int speaker = 1;
  CHECK(!param(ctx, 0x100100b9, sizeof(speaker), &speaker));
  CHECK(!param(ctx, 0x100100ba, sizeof(cap), &cap));
  device(ctx, 2);
  int folding = 1, rotation = bank == 0 ? 1 : 0;
  CHECK(!param(ctx, 0x100100c0, sizeof(folding), &folding));
  CHECK(!param(ctx, 0x100100bf, sizeof(rotation), &rotation));
  CHECK(!speaker_param(ctx, 0x100100be, sizeof(index), &index));
  CHECK(!speaker_param(ctx, 0x100100c2, sizeof(db), &db));
  level(ctx, 1);
  enable(ctx);
  const int width = __builtin_popcount(mask), samples = 480 * width;
  float in[480 * 12], copy[480 * 12], reference[960], output[960];
  unsigned rng = 0x49623;
  float edges[] = {
      1,          -1,          1.25f, -1.25f, 0x1.fffffep-1f, -0x1.fffffep-1f,
      0x1.8p-31f, -0x1.8p-31f, 0.0f,  -0.0f};
  for (int block = 0; block < width + 10; ++block) {
    for (int f = 0; f < 480; ++f)
      for (int ch = 0; ch < width; ++ch) {
        rng = rng * 1664525u + 1013904223u;
        float value = (int(rng >> 8) - 8388608) / 16777216.0f;
        if (block == 0 || block >= width + 5)
          value = 0;
        else if (block <= width && ch != block - 1)
          value = 0;
        else if (block == width + 2)
          value = edges[(ch + f) % 10];
        in[f * width + ch] = value;
      }
    memcpy(copy, in, samples * sizeof(float));
    if (block == 2) {
      std::fill_n(output, 960, 1.0f);
      CHECK(sheng_speaker_pcm_process(pcm, in, samples - 1, output, 960) ==
            -EINVAL);
      CHECK(sheng_speaker_pcm_process(pcm, in, samples, output, 959) ==
            -EINVAL);
      float last = in[samples - 1];
      in[samples - 1] = NAN;
      CHECK(sheng_speaker_pcm_process(pcm, in, samples, output, 960) ==
            -EINVAL);
      in[samples - 1] = last;
      CHECK(
          std::all_of(output, output + 960, [](float v) { return v == 1.0f; }));
    }
    auto result = process(ctx, in, reference, samples);
    CHECK(result.status == 0 && result.consumed == samples &&
          result.produced == 960);
    float *actual = block % 2 ? copy : output;
    CHECK(!sheng_speaker_pcm_process(pcm, copy, samples, actual, 960));
    for (int i = 0; i < 960; ++i)
      if (memcmp(actual + i, reference + i, 4)) {
        fprintf(stderr,
                "MISMATCH mask=%#x cap=%u block=%d sample=%d expected=%a "
                "actual=%a\n",
                mask, cap, block, i, reference[i], actual[i]);
        return 1;
      }
    CHECK(fwrite(actual, sizeof(float), 960, capture) == 960);
  }
  destroy(ctx);
  free(ctx);
  CHECK(!sheng_speaker_pcm_close(&pcm) && !pcm &&
        !sheng_speaker_pcm_close(&pcm));
  return fclose(capture);
}
