#include "headphones.h"
#include <errno.h>
#include <fcntl.h>
#include <math.h>
#include <stdlib.h>
#include <sys/stat.h>
#include <unistd.h>

enum {
  FRAMES = 480,
  PROFILE_SIZE = 56280,
  PARAM_SIZE = 53208,
  ROOM_SIZE = 429420
};
struct controls {
  int index;
  float db;
};
extern int oplus_algo_spat_get_version(void);
extern int oplus_algo_spat_get_objsize(int);
extern int oplus_algo_spat_get_wsbufsize(int);
extern int oplus_algo_spat_create_init_obj(void **, void *, void *, int);
extern void *oplus_algo_spat_get_audiox_handle(void *);
extern int oplus_algo_spat_update_obj(void *, int, int, int, int, int, int);
extern int oplus_algo_audiox_set_dev(void *, int);
extern int oplus_algo_audiox_set_type(void *, int);
extern int oplus_algo_spat_set_paras(void *, float *, int);
extern int oplus_algo_spat_reinit_obj(void *);
extern int oplus_algo_spat_roommodel_set(void *, void *, int);
extern int oplus_algo_spat_process(void *, int32_t *, int32_t *, int, int,
                                   float *, struct controls *);
extern void *oplus_algo_spat_get_aide_handle(void *);
extern int ncnn_model_close(void *);

struct sheng_hp_pcm {
  void *object, *work, *core;
  unsigned width, active;
  int error;
  float profile[PARAM_SIZE / sizeof(float)];
  uint32_t room[ROOM_SIZE / sizeof(uint32_t)];
  int32_t planes[12 * FRAMES], stereo[2 * FRAMES];
};

static int read_asset(int dir, const char *name, size_t size, void *dst,
                      size_t bytes) {
  int fd = openat(dir, name, O_RDONLY | O_CLOEXEC | O_NOFOLLOW);
  if (fd < 0)
    return -errno;
  struct stat st;
  int rc = fstat(fd, &st) ? -errno : 0;
  if (!rc && (!S_ISREG(st.st_mode) || st.st_size != (off_t)size))
    rc = -EINVAL;
  while (!rc && bytes) {
    ssize_t got = read(fd, dst, bytes);
    if (got < 0 && errno == EINTR)
      continue;
    if (got <= 0) {
      rc = got ? -errno : -EIO;
      break;
    }
    dst = (char *)dst + got;
    bytes -= (size_t)got;
  }
  close(fd);
  return rc;
}

int sheng_hp_close(sheng_hp_pcm **slot) {
  if (!slot)
    return -EINVAL;
  sheng_hp_pcm *s = *slot;
  if (!s)
    return 0;
  void *aide = s->core ? oplus_algo_spat_get_aide_handle(s->core) : NULL;
  int rc = aide ? ncnn_model_close(aide) : 0;
  free(s->work);
  free(s->object);
  free(s);
  *slot = NULL;
  return rc;
}

int sheng_hp_open(sheng_hp_pcm **slot, const char *dir, uint32_t route,
                  unsigned rate, uint32_t in_mask, uint32_t out_mask,
                  unsigned cap) {
  if (!slot || *slot || !dir)
    return -EINVAL;
  if (route != 0x80 && route != 0x100 && route != 0x20000000)
    return -ENOTSUP;
  if (rate != 48000 || out_mask != 3 ||
      (in_mask != 3 && in_mask != 0x3f && in_mask != 0x63f &&
       in_mask != 0x2d63f) ||
      (cap != 2 && cap != 4 && cap != 6 && cap != 8 && cap != 12))
    return -EINVAL;
  int obj = oplus_algo_spat_get_objsize(1),
      work = oplus_algo_spat_get_wsbufsize(1);
  if (oplus_algo_spat_get_version() != 0x25122401 || obj != 3627136 ||
      work != 1615776)
    return -ENOTSUP;
  int fd = open(dir, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
  if (fd < 0)
    return -errno;
  sheng_hp_pcm *s = calloc(1, sizeof(*s));
  if (!s) {
    close(fd);
    return -ENOMEM;
  }
  int rc = read_asset(fd, "HP_MUSIC_BLUETOOTH.bin", PROFILE_SIZE, s->profile,
                      PARAM_SIZE);
  if (!rc)
    rc = read_asset(fd, "SPAT_AUDIOX_ROOMMODEL_MUSIC.bin", ROOM_SIZE, s->room,
                    ROOM_SIZE);
  close(fd);
  if (rc)
    goto fail;
  s->object = calloc(1, obj);
  s->work = calloc(1, work);
  if (!s->object || !s->work) {
    rc = -ENOMEM;
    goto fail;
  }
  rc = oplus_algo_spat_create_init_obj(&s->core, s->object, s->work, 1);
  if (rc || !s->core) {
    if (!rc)
      rc = -EIO;
    goto fail;
  }
  void *audiox = oplus_algo_spat_get_audiox_handle(s->core);
  if (!audiox) {
    rc = -EIO;
    goto fail;
  }
  // c17 setDevice(A2DP), music, stationary pose, initial OEM control values.
  rc = oplus_algo_spat_update_obj(s->core, 1, 0, 5, 1, 0, 0);
  if (!rc)
    rc = oplus_algo_audiox_set_dev(audiox, 1);
  if (!rc)
    rc = oplus_algo_audiox_set_type(audiox, 0);
  if (!rc)
    rc = oplus_algo_spat_set_paras(s->core, s->profile, PARAM_SIZE);
  if (!rc)
    rc = oplus_algo_spat_reinit_obj(s->core);
  if (!rc)
    rc = oplus_algo_spat_roommodel_set(s->core, s->room, ROOM_SIZE);
  if (rc)
    goto fail;
  s->width = __builtin_popcount(in_mask);
  s->active = cap < s->width ? cap : s->width;
  *slot = s;
  return 0;
fail:
  sheng_hp_close(&s);
  return rc;
}

int sheng_hp_process(sheng_hp_pcm *s, const float *in, size_t samples,
                     float *out, size_t capacity) {
  if (!s || !in || !out || samples != s->width * FRAMES ||
      capacity < 2 * FRAMES)
    return -EINVAL;
  if (s->error)
    return s->error;
  for (unsigned ch = 0; ch < s->width; ++ch) {
    for (unsigned f = 0; f < FRAMES; ++f) {
      float v = in[f * s->width + ch];
      if (!isfinite(v))
        return -EINVAL;
      s->planes[ch * FRAMES + f] = v >= 1    ? INT32_MIN
                                   : v <= -1 ? INT32_MAX
                                             : (int32_t)(v * -0x1p31f);
    }
  }
  float pose[8] = {1};
  struct controls ctl = {16, 0.0f};
  s->error = oplus_algo_spat_process(s->core, s->planes, s->stereo, s->active,
                                     FRAMES, pose, &ctl);
  if (s->error)
    return s->error;
  for (unsigned f = 0; f < FRAMES; ++f) {
    out[2 * f] = s->stereo[f] * -0x1p-31f;
    out[2 * f + 1] = s->stereo[FRAMES + f] * -0x1p-31f;
  }
  return 0;
}
