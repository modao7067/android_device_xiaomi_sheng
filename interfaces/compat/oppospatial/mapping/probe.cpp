#include "donor_fixture.hpp"
static FILE *capture;
static int lane, width, calls;
// Observe input at the real external PCM boundary, then forward unchanged.
extern "C" int oplus_algo_spat_process(void *h, int *in, int *out, int channels,
                                       int frames, float *pose, void *ctl) {
  using Fn = decltype(&oplus_algo_spat_process);
  static auto real = (Fn)dlsym(dlopen("liboplus_audiox.so", RTLD_NOW),
                               "oplus_algo_spat_process");
  if (!real || real == oplus_algo_spat_process || frames != 480 ||
      channels < 1 || channels > 12)
    abort();
  if (channels > width)
    abort();
  // Capture the converted full block before the core and the real return code.
  if (fwrite(in, sizeof(int), width * frames, capture) !=
      size_t(width * frames))
    abort();
  int rc = real(h, in, out, channels, frames, pose, ctl);
  fprintf(stderr, "TAP width=%d arg=%d frames=%d rc=%d\n", width, channels,
          frames, rc);
  if (rc)
    abort();
  calls++;
  return rc;
}
int main(int argc, char **argv) {
  if (argc != 5 || !(capture = fopen(argv[4], "wb")))
    return 2;
  int mask = strtol(argv[1], nullptr, 0);
  if (!valid(mask, 3))
    return 2;
  width = __builtin_popcount((unsigned)mask);
  void *ctx = construct_pcm(mask);
  int speaker = 1, cap = atoi(argv[3]);
  if (param(ctx, 0x100100b9, 4, &speaker) || param(ctx, 0x100100ba, 4, &cap))
    return 5;
  device(ctx, 2);
  level(ctx, 1);
  enable(ctx);
  float in[480 * 12] = {}, out[480 * 2] = {};
  lane = atoi(argv[2]);
  if (lane < -2 || lane >= width)
    return 2;
  for (int block = 0; block < 4; block++) {
    for (int f = 0; f < 480; f++)
      for (int j = 0; j < width; j++) {
        // Sparse time-and-channel markers first, then a different signed code
        // per lane.
        int k = block == 0
                    ? (f == 1 + 11 * j ? 3
                       : f == 471 - j  ? -2
                                       : 0)
                    : ((f * (2 * j + 3) + f / 17 + 3 * block + j) % 17) - 8;
        in[f * width + j] = (j == lane || lane == -2) ? k / 32.0f : 0.0f;
      }
    auto s = process(ctx, in, out, 480 * width);
    if (s.status || s.consumed != 480 * width || s.produced != 960 ||
        calls != block + 1)
      return 6;
    if (fwrite(out, sizeof(float), 960, capture) != 960)
      return 7;
  }
  destroy(ctx);
  free(ctx);
  return fclose(capture) != 0;
}
