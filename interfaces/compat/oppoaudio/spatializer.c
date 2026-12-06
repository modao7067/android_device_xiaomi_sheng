#include "spatializer.h"

#include <errno.h>
#include <stdlib.h>
#include <string.h>

// ODM build in inputs.tsv. Call sites in libOplusSpatializerAidl.so:
// prepareForProfileBuffers 0x1055a0, process 0x106708, tuning 0x107864,
// reinit 0x10789c, room model 0x1080fc, releaseProfileBuffers 0x108278.
struct controls { int flag; float volume; };
extern int oplus_algo_spat_get_version(void);
extern int oplus_algo_spat_get_objsize(int);
extern int oplus_algo_spat_get_wsbufsize(int);
extern int oplus_algo_spat_create_init_obj(void **, void *, void *, int);
extern int oplus_algo_spat_set_paras(void *, float *, int);
extern int oplus_algo_spat_reinit_obj(void *);
extern int oplus_algo_spat_roommodel_set(void *, void *, int);
extern int oplus_algo_spat_process(void *, int32_t *, int32_t *, int, int,
                                   float *, struct controls *);
extern void *oplus_algo_spat_get_aide_handle(void *);
extern int ncnn_model_close(void *);

struct sheng_spat {
    void *object, *work, *handle, *room;
    float *hp;
    int error;
    int32_t input[SHENG_SPAT_INPUT_SAMPLES];
    int32_t output[SHENG_SPAT_INPUT_SAMPLES];
};

int sheng_spat_close(sheng_spat **slot) {
    if (!slot) return -EINVAL;
    sheng_spat *s = *slot;
    if (!s) return 0;
    *slot = NULL;
    int rc = 0;
    if (s->handle) {
        void *aide = oplus_algo_spat_get_aide_handle(s->handle);
        if (aide) rc = ncnn_model_close(aide);
    }
    free(s->object);
    free(s->work);
    free(s->room);
    free(s->hp);
    free(s);
    return rc;
}

int sheng_spat_open(sheng_spat **slot, const void *hp, size_t hp_bytes,
                    const void *room, size_t room_bytes) {
    if (!slot || *slot || hp_bytes != (hp ? SHENG_SPAT_HP_BYTES : 0) ||
        room_bytes != (room ? SHENG_SPAT_ROOM_BYTES : 0)) return -EINVAL;
    if (oplus_algo_spat_get_version() != 0x25122401) return -ENOTSUP;
    const int obj = oplus_algo_spat_get_objsize(0);
    const int ws = oplus_algo_spat_get_wsbufsize(0);
    if (obj != 4228368 || ws != 1925088) return -ENOTSUP;

    sheng_spat *s = calloc(1, sizeof(*s));
    if (!s) return -ENOMEM;
    int rc = -ENOMEM;
    s->object = calloc(1, obj);
    s->work = calloc(1, ws);
    enum { hp_payload = SHENG_SPAT_HP_BYTES - 0xc00 };
    if (hp) s->hp = malloc(hp_payload);
    if (room) s->room = malloc(room_bytes);
    if (!s->object || !s->work || (hp && !s->hp) || (room && !s->room)) goto fail;

    rc = oplus_algo_spat_create_init_obj(&s->handle, s->object, s->work, 0);
    if (rc) goto fail;
    if (!s->handle) { rc = -EIO; goto fail; }
    if (hp) {
        memcpy(s->hp, hp, hp_payload);
        rc = oplus_algo_spat_set_paras(s->handle, s->hp, hp_payload);
        if (rc) goto fail;
        rc = oplus_algo_spat_reinit_obj(s->handle);
        if (rc) goto fail;
    }
    if (room) {
        memcpy(s->room, room, room_bytes);
        rc = oplus_algo_spat_roommodel_set(s->handle, s->room, room_bytes);
        if (rc) goto fail;
    }
    *slot = s;
    return 0;
fail:
    sheng_spat_close(&s);
    return rc;
}

int sheng_spat_process(sheng_spat *s, const int32_t *input, size_t input_samples,
                       int32_t *output, size_t output_capacity) {
    if (!s || !input || !output || input_samples != SHENG_SPAT_INPUT_SAMPLES ||
        output_capacity < SHENG_SPAT_OUTPUT_SAMPLES) return -EINVAL;
    if (s->error) return s->error;
    memcpy(s->input, input, sizeof(s->input));
    memset(s->output, 0, sizeof(s->output));
    float pose[8] = {0};
    struct controls ctl = {0, 1.0f};
    s->error = oplus_algo_spat_process(s->handle, s->input, s->output, 6,
                                       SHENG_SPAT_FRAMES, pose, &ctl);
    if (!s->error) memcpy(output, s->output, SHENG_SPAT_OUTPUT_SAMPLES * sizeof(*output));
    return s->error;
}
