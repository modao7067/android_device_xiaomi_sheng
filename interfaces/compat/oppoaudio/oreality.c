#include "oreality.h"
#ifdef SHENG_AUDIOX_DLOPEN
#include <dlfcn.h>
#endif
#include <errno.h>
#include <stdlib.h>
#include <string.h>

struct controls {
  int flag;
  float volume;
};
extern int oplus_algo_spat_get_objsize_stereo(int);
extern int oplus_algo_spat_get_wsbufsize_stereo(int);
extern int oplus_algo_spat_create_init_obj_stereo(void **, void *, void *, int);
extern int oplus_algo_spat_set_paras(void *, float *, int);
extern int oplus_algo_spat_reinit_obj(void *);
extern int oplus_algo_spat_roommodel_set(void *, void *, int);
extern int oplus_algo_spat_process_stereo(void *, int32_t *, int32_t *, int,
                                          struct controls *);
extern void *oplus_algo_spat_get_aide_handle(void *);
extern int ncnn_model_close(void *);

struct sheng_oreality {
#ifdef SHENG_AUDIOX_DLOPEN
  void *library;
  __typeof__(&oplus_algo_spat_get_objsize_stereo)
      oplus_algo_spat_get_objsize_stereo;
  __typeof__(&oplus_algo_spat_get_wsbufsize_stereo)
      oplus_algo_spat_get_wsbufsize_stereo;
  __typeof__(&oplus_algo_spat_create_init_obj_stereo)
      oplus_algo_spat_create_init_obj_stereo;
  __typeof__(&oplus_algo_spat_set_paras) oplus_algo_spat_set_paras;
  __typeof__(&oplus_algo_spat_reinit_obj) oplus_algo_spat_reinit_obj;
  __typeof__(&oplus_algo_spat_roommodel_set) oplus_algo_spat_roommodel_set;
  __typeof__(&oplus_algo_spat_process_stereo) oplus_algo_spat_process_stereo;
  __typeof__(&oplus_algo_spat_get_aide_handle) oplus_algo_spat_get_aide_handle;
  __typeof__(&ncnn_model_close) ncnn_model_close;
#endif
  void *object, *work, *room;
  float *hp;
  void *handle;
  int error;
  int32_t input[SHENG_OREALITY_SAMPLES];
  int32_t output[SHENG_OREALITY_SAMPLES];
};

#ifdef SHENG_AUDIOX_DLOPEN
#define CORE(name) (s->name)
#else
#define CORE(name) name
#endif

int sheng_oreality_close(sheng_oreality **slot) {
  if (!slot)
    return -EINVAL;
  sheng_oreality *s = *slot;
  if (!s)
    return 0;
  *slot = NULL;
  int rc = 0;
  if (s->handle) {
    void *aide = CORE(oplus_algo_spat_get_aide_handle)(s->handle);
    if (aide)
      rc = CORE(ncnn_model_close)(aide);
  }
  free(s->object);
  free(s->work);
  free(s->room);
  free(s->hp);
#ifdef SHENG_AUDIOX_DLOPEN
  if (s->library)
    dlclose(s->library);
#endif
  free(s);
  return rc;
}

int sheng_oreality_open(sheng_oreality **slot, const void *hp, size_t hp_bytes,
                        const void *room, size_t room_bytes) {
  if (!slot || *slot || hp_bytes != (hp ? SHENG_OREALITY_HP_BYTES : 0) ||
      room_bytes != (room ? SHENG_OREALITY_ROOM_BYTES : 0))
    return -EINVAL;
  sheng_oreality *s = calloc(1, sizeof(*s));
  if (!s)
    return -ENOMEM;
  int rc = -ENODEV;
#ifdef SHENG_AUDIOX_DLOPEN
  // Keep the stock runtime mapped across effect lifetimes and process teardown.
  s->library =
      dlopen("liboplus_audiox.so", RTLD_NOW | RTLD_LOCAL | RTLD_NODELETE);
  if (!s->library)
    goto fail;
#define RESOLVE(name)                                                          \
  if (!(s->name = dlsym(s->library, #name)))                                   \
  goto fail
  RESOLVE(oplus_algo_spat_get_objsize_stereo);
  RESOLVE(oplus_algo_spat_get_wsbufsize_stereo);
  RESOLVE(oplus_algo_spat_create_init_obj_stereo);
  RESOLVE(oplus_algo_spat_set_paras);
  RESOLVE(oplus_algo_spat_reinit_obj);
  RESOLVE(oplus_algo_spat_roommodel_set);
  RESOLVE(oplus_algo_spat_process_stereo);
  RESOLVE(oplus_algo_spat_get_aide_handle);
  RESOLVE(ncnn_model_close);
#undef RESOLVE
#endif
  int obj = CORE(oplus_algo_spat_get_objsize_stereo)(0);
  int ws = CORE(oplus_algo_spat_get_wsbufsize_stereo)(0);
  if (obj != 3785904 || ws != 1728096) {
    rc = -ENOTSUP;
    goto fail;
  }
  rc = -ENOMEM;
  s->object = calloc(1, obj);
  s->work = calloc(1, ws);
  enum { payload = SHENG_OREALITY_HP_BYTES - 0xc00 };
  if (hp)
    s->hp = malloc(payload);
  if (room)
    s->room = malloc(room_bytes);
  if (!s->object || !s->work || (hp && !s->hp) || (room && !s->room))
    goto fail;
  rc = CORE(oplus_algo_spat_create_init_obj_stereo)(&s->handle, s->object,
                                                    s->work, 0);
  if (rc)
    goto fail;
  if (!s->handle) {
    rc = -EIO;
    goto fail;
  }
  if (hp) {
    memcpy(s->hp, hp, payload);
    rc = CORE(oplus_algo_spat_set_paras)(s->handle, s->hp, payload);
    if (rc)
      goto fail;
    rc = CORE(oplus_algo_spat_reinit_obj)(s->handle);
    if (rc)
      goto fail;
  }
  if (room) {
    memcpy(s->room, room, room_bytes);
    rc = CORE(oplus_algo_spat_roommodel_set)(s->handle, s->room, room_bytes);
    if (rc)
      goto fail;
  }
  *slot = s;
  return 0;
fail:
  sheng_oreality_close(&s);
  return rc;
}

int sheng_oreality_process(sheng_oreality *s, const int32_t *input,
                           size_t input_samples, int32_t *output,
                           size_t output_capacity) {
  if (!s || !input || !output || input_samples != SHENG_OREALITY_SAMPLES ||
      output_capacity < SHENG_OREALITY_SAMPLES)
    return -EINVAL;
  if (s->error)
    return s->error;
  for (size_t frame = 0; frame < SHENG_OREALITY_FRAMES; ++frame) {
    s->input[frame] = input[2 * frame];
    s->input[SHENG_OREALITY_FRAMES + frame] = input[2 * frame + 1];
  }
  memset(s->output, 0, sizeof(s->output));
  struct controls ctl = {0, 1.0f};
  s->error = CORE(oplus_algo_spat_process_stereo)(
      s->handle, s->input, s->output, SHENG_OREALITY_FRAMES, &ctl);
  if (!s->error) {
    for (size_t frame = 0; frame < SHENG_OREALITY_FRAMES; ++frame) {
      output[2 * frame] = s->output[frame];
      output[2 * frame + 1] = s->output[SHENG_OREALITY_FRAMES + frame];
    }
  }
  return s->error;
}
