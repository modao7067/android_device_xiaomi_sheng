// Test-only adapter: acknowledge priming, then fail the first live request.
#include "../direct/direct.h"
#include <stdio.h>
#include <stdlib.h>
struct sheng_histen_direct { int calls; };
int sheng_histen_direct_open(struct sheng_histen_direct **out) {
  *out = calloc(1, sizeof(**out));
  return *out ? 0 : -1;
}
int sheng_histen_direct_process(struct sheng_histen_direct *s, const float *in, float *out) {
  (void)in;
  (void)out;
  if (s->calls++ == 0) return 0;
  fputs("injected direct process error\n", stderr);
  return -1;
}
void sheng_histen_direct_close(struct sheng_histen_direct *s) { free(s); }
