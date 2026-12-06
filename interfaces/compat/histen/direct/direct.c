/* SPDX-License-Identifier: Apache-2.0 */
#include "direct.h"
#include <errno.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

/* AArch64 ABI from EffectCreate, core Init, SetPara and Apply call sites. */
struct banks { void *area[3]; };
struct model_io {
    uint64_t id;
    int (*set)(uint64_t, const void *, size_t);
    int (*get)(uint64_t, void *, size_t);
};
struct parameters { unsigned char scalar[7848]; const void *prm[10]; };
struct block { float *in, *out; uint32_t fields[7]; };
_Static_assert(sizeof(struct banks) == 24 && sizeof(struct parameters) == 7928, "AArch64 core ABI");
extern int AudioHistenMobileGetSize(uint32_t *sizes);
extern int AudioHistenMobileInit(struct banks *, struct banks *, void *, const struct model_io *);
extern int AudioHistenMobileSetPara(struct banks *, void *, const struct parameters *);
extern int AudioHistenMobileApply(struct banks *, struct banks *, void *, struct block *);
extern const unsigned char scene[], lph[], tws[], sur[], teh[], reb[], hrtf[], er[], hvs_reb[];

struct sheng_histen_direct {
    struct banks banks[2];
    void *scratch;
    struct parameters params;
    _Alignas(16) float in[480], out[480];
    int fault;
};

/* No model is selected on this profile. Reject any unexpected model I/O. */
static _Thread_local int model_error;
static int unsupported_input(uint64_t id, const void *buf, size_t size) {
    (void)id; (void)buf; (void)size;
    return model_error = -ENOTSUP;
}
static int unsupported_output(uint64_t id, void *buf, size_t size) {
    return unsupported_input(id, buf, size);
}
static const struct model_io no_model = {0, unsupported_input, unsupported_output};

void sheng_histen_direct_close(struct sheng_histen_direct *s) {
    if (!s) return;
    for (size_t bank = 0; bank < 2; ++bank)
        for (size_t slot = 0; slot < 3; ++slot) free(s->banks[bank].area[slot]);
    free(s->scratch);
    free(s);
}

int sheng_histen_direct_open(struct sheng_histen_direct **out) {
    if (!out) return -EINVAL;
    *out = NULL;
    _Alignas(8) uint32_t sizes[4] = {0};
    const uint32_t expected[] = {35264, 1040920, 64, 116268};
    int rc = AudioHistenMobileGetSize(sizes);
    if (rc) return rc;
    if (memcmp(sizes, expected, sizeof(sizes))) return -ENOTSUP;
    struct sheng_histen_direct *s = calloc(1, sizeof(*s));
    if (!s) return -ENOMEM;
    for (size_t bank = 0; bank < 2; ++bank) {
        for (size_t slot = 0; slot < 3; ++slot) {
            s->banks[bank].area[slot] = calloc(1, sizes[slot]);
            if (!s->banks[bank].area[slot]) goto nomem;
        }
    }
    s->scratch = calloc(1, sizes[3]);
    if (!s->scratch) goto nomem;
    const void *const assets[] = {lph, tws, tws, sur, teh, reb, NULL, hrtf, er, hvs_reb};
    memcpy(s->params.scalar, scene, sizeof(s->params.scalar));
    memcpy(s->params.prm, assets, sizeof(assets));
    model_error = 0;
    rc = AudioHistenMobileInit(&s->banks[0], &s->banks[1], s->scratch, &no_model);
    if (!rc && !model_error) rc = AudioHistenMobileSetPara(&s->banks[0], s->scratch, &s->params);
    if (rc || model_error) { sheng_histen_direct_close(s); return rc ? rc : model_error; }
    *out = s;
    return 0;
nomem:
    sheng_histen_direct_close(s);
    return -ENOMEM;
}

int sheng_histen_direct_process(struct sheng_histen_direct *s, const float *in, float *out) {
    if (!s || !in || !out) return -EINVAL;
    if (s->fault) return s->fault;
    memcpy(s->in, in, sizeof(s->in));
    struct block frame = {s->in, s->out, {240, 1, 3, 0, 2, 2, 1}};
    model_error = 0;
    int rc = AudioHistenMobileApply(&s->banks[0], &s->banks[1], s->scratch, &frame);
    if (rc || model_error) return s->fault = rc ? rc : model_error;
    memcpy(out, s->out, sizeof(s->out));
    return 0;
}
