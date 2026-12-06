#include "../mapping/donor_fixture.hpp"
#define CORE(fn)                                                               \
  static auto real =                                                           \
      (decltype(&fn))dlsym(dlopen("liboplus_audiox.so", RTLD_NOW), #fn)
extern "C" int oplus_algo_spat_create_init_obj(void **h, void *o, void *w,
                                               int p) {
  CORE(oplus_algo_spat_create_init_obj);
  int rc = real(h, o, w, p);
  fprintf(stderr, "TRACE create p=%d rc=%d\n", p, rc);
  return rc;
}
extern "C" int oplus_algo_spat_set_paras(void *h, float *p, int n) {
  CORE(oplus_algo_spat_set_paras);
  int rc = real(h, p, n);
  fprintf(stderr, "TRACE para n=%d rc=%d\n", n, rc);
  return rc;
}
extern "C" int oplus_algo_audiox_set_dev(void *h, int p) {
  CORE(oplus_algo_audiox_set_dev);
  int rc = real(h, p);
  fprintf(stderr, "TRACE dev=%d rc=%d\n", p, rc);
  return rc;
}
extern "C" int oplus_algo_audiox_set_type(void *h, int p) {
  CORE(oplus_algo_audiox_set_type);
  int rc = real(h, p);
  fprintf(stderr, "TRACE type=%d rc=%d\n", p, rc);
  return rc;
}
extern "C" int oplus_algo_spat_update_obj(void *h, int a, int b, int c, int d,
                                          int e, int f) {
  CORE(oplus_algo_spat_update_obj);
  int rc = real(h, a, b, c, d, e, f);
  fprintf(stderr, "TRACE update=%d,%d,%d,%d,%d,%d rc=%d\n", a, b, c, d, e, f,
          rc);
  return rc;
}
struct Controls {
  int index;
  float db;
};
extern "C" int oplus_algo_spat_process(void *h, int *in, int *out, int ch,
                                       int frames, float *q, Controls *p) {
  CORE(oplus_algo_spat_process);
  fprintf(stderr,
          "TRACE frames=%d channels=%d quaternion=%g,%g,%g,%g index=%d db=%g\n",
          frames, ch, q[0], q[1], q[2], q[3], p->index, p->db);
  return real(h, in, out, ch, frames, q, p);
}
int main() {
  int cap = 6;
  void *ctx = construct_pcm(63);
  device(ctx, 128);
  param(ctx, 0x100100ba, 4, &cap);
  level(ctx, 1);
  enable(ctx);
  float in[2880] = {}, out[960] = {};
  auto s = process(ctx, in, out, 2880);
  destroy(ctx);
  free(ctx);
  return s.status;
}
