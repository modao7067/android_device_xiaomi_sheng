#include "speaker.h"

#include <errno.h>
#include <fcntl.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

enum { PROFILE_BYTES = 56280, PAYLOAD = PROFILE_BYTES - 0xc00, ROOM_BYTES = 199580 };
struct controls { int index; float volume_db; };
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
extern int oplus_algo_spat_process(void *, int32_t *, int32_t *, int, int, float *, struct controls *);
extern void *oplus_algo_spat_get_aide_handle(void *);
extern int ncnn_model_close(void *);

struct sheng_speaker_spatial {
    void *object, *work, *handle;
    float profile[PAYLOAD / sizeof(float)];
    uint32_t room[ROOM_BYTES / sizeof(uint32_t)];
    int32_t input[SPK_INPUT], output[SPK_OUTPUT];
    struct controls controls;
    int error;
};

static int read_asset(int dir, const char *name, size_t size, void *dst, size_t bytes) {
    int fd = openat(dir, name, O_RDONLY | O_CLOEXEC);
    if (fd < 0) return -errno;
    struct stat st;
    int rc = 0;
    if (fstat(fd, &st) < 0) rc = -errno;
    else if (!S_ISREG(st.st_mode) || st.st_size != (off_t)size) rc = -EINVAL;
    size_t done = 0;
    while (!rc && done < bytes) {
        ssize_t n = read(fd, (char *)dst + done, bytes - done);
        if (n > 0) done += (size_t)n;
        else if (!n) rc = -EIO;
        else if (errno != EINTR) rc = -errno;
    }
    close(fd);
    return rc;
}

int sheng_speaker_close(sheng_speaker_spatial **slot) {
    if (!slot) return -EINVAL;
    sheng_speaker_spatial *s = *slot;
    if (!s) return 0;
    *slot = NULL;
    void *aide = s->handle ? oplus_algo_spat_get_aide_handle(s->handle) : NULL;
    int rc = aide ? ncnn_model_close(aide) : 0;
    free(s->work);
    free(s->object);
    free(s);
    return rc;
}

int sheng_speaker_open(sheng_speaker_spatial **slot, const char *dir,
                       unsigned index, float db, unsigned bank) {
    static const int levels[] = {1,1,1,1,2,2,2,2,3,3,3,3,4,4,4,5,5};
    if (!slot || *slot || !dir || index > 16 || bank > 1 || !isfinite(db) ||
        db > 0 || db < -758.0f) return -EINVAL;
    if (oplus_algo_spat_get_version() != 0x25122401 ||
        oplus_algo_spat_get_objsize(0) != 4228368 ||
        oplus_algo_spat_get_wsbufsize(0) != 1925088) return -ENOTSUP;
    int fd = open(dir, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (fd < 0) return -errno;
    sheng_speaker_spatial *s = calloc(1, sizeof(*s));
    if (!s) { close(fd); return -ENOMEM; }
    int level = levels[index];
    char name[32];
    snprintf(name, sizeof(name), "SPK_MOVIE_lvl%u.bin", level + 5 * bank);
    int rc = read_asset(fd, name, PROFILE_BYTES, s->profile, PAYLOAD);
    if (!rc) rc = read_asset(fd, "SPAT_AUDIOX_ROOMMODEL_MUSIC_SPK.bin", ROOM_BYTES,
                             s->room, ROOM_BYTES);
    close(fd);
    if (rc) goto fail;
    s->object = calloc(1, 4228368);
    s->work = calloc(1, 1925088);
    if (!s->object || !s->work) { rc = -ENOMEM; goto fail; }
    rc = oplus_algo_spat_create_init_obj(&s->handle, s->object, s->work, 0);
    if (rc || !s->handle) { if (!rc) rc = -EIO; goto fail; }
    void *audiox = oplus_algo_spat_get_audiox_handle(s->handle);
    if (!audiox) { rc = -EIO; goto fail; }
    // OEM session loadpara (0x1072c0): dev 0 speaker, service 0 music,
    // selected level and bank, remaining session fields at initial zero.
    rc = oplus_algo_spat_update_obj(s->handle, 0, 0, level, bank, 0, 0);
    if (!rc) rc = oplus_algo_audiox_set_dev(audiox, 0);
    if (!rc) rc = oplus_algo_audiox_set_type(audiox, 0);
    if (!rc) rc = oplus_algo_spat_set_paras(s->handle, s->profile, PAYLOAD);
    if (!rc) rc = oplus_algo_spat_reinit_obj(s->handle);
    if (!rc) rc = oplus_algo_spat_roommodel_set(s->handle, s->room, ROOM_BYTES);
    if (rc) goto fail;
    s->controls = (struct controls){(int)index, db};
    *slot = s;
    return 0;
fail:
    sheng_speaker_close(&s);
    return rc;
}

int sheng_speaker_process(sheng_speaker_spatial *s, const int32_t *input, size_t samples,
                          int32_t *output, size_t capacity) {
    if (!s || !input || !output || samples != SPK_INPUT || capacity < SPK_OUTPUT) return -EINVAL;
    if (s->error) return s->error;
    memcpy(s->input, input, sizeof(s->input));
    float pose[8] = {0};
    struct controls controls = s->controls;
    s->error = oplus_algo_spat_process(s->handle, s->input, s->output, 4, SPK_FRAMES,
                                       pose, &controls);
    if (!s->error) memcpy(output, s->output, sizeof(s->output));
    return s->error;
}
