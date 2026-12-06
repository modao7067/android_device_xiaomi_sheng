#include "speaker_pcm.h"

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

static int render(sheng_speaker_spatial *s, int32_t *input, int channels, float pose_w) {
    float pose[8] = {pose_w};
    struct controls controls = s->controls;
    s->error = oplus_algo_spat_process(s->handle, input, s->output, channels, SPK_FRAMES,
                                       pose, &controls);
    return s->error;
}

int sheng_speaker_process(sheng_speaker_spatial *s, const int32_t *input, size_t samples,
                          int32_t *output, size_t capacity) {
    if (!s || !input || !output || samples != SPK_INPUT || capacity < SPK_OUTPUT) return -EINVAL;
    if (s->error) return s->error;
    memcpy(s->input, input, sizeof(s->input));
    render(s, s->input, 4, 0.0f);
    if (!s->error) memcpy(output, s->output, sizeof(s->output));
    return s->error;
}

struct sheng_speaker_pcm {
    sheng_speaker_spatial *core;
    unsigned width, active;
    int32_t planes[12 * SPK_FRAMES];
};

static unsigned mask_width(uint32_t mask) {
    switch (mask) {
    case 0x3: return 2;
    case 0x3f: return 6;
    case 0x63f: return 8;
    case 0x2d63f: return 12;
    default: return 0;
    }
}

int sheng_speaker_pcm_open(sheng_speaker_pcm **slot, const char *dir,
                           unsigned rate, uint32_t input_mask, uint32_t output_mask,
                           unsigned cap, unsigned index, float db, unsigned bank) {
    unsigned width = mask_width(input_mask);
    if (!slot || *slot || rate != 48000 || !width || output_mask != 3 ||
        (cap != 2 && cap != 4 && cap != 6 && cap != 8 && cap != 12)) return -EINVAL;
    sheng_speaker_pcm *s = calloc(1, sizeof(*s));
    if (!s) return -ENOMEM;
    int rc = sheng_speaker_open(&s->core, dir, index, db, bank);
    if (rc) { free(s); return rc; }
    s->width = width;
    s->active = cap < width ? cap : width;
    *slot = s;
    return 0;
}

int sheng_speaker_pcm_process(sheng_speaker_pcm *s, const float *input, size_t samples,
                              float *output, size_t capacity) {
    if (!s || !input || !output || samples != s->width * SPK_FRAMES || capacity < SPK_OUTPUT)
        return -EINVAL;
    if (s->core->error) return s->core->error;
    for (unsigned ch = 0; ch < s->width; ++ch) {
        for (size_t f = 0; f < SPK_FRAMES; ++f) {
            float v = input[f * s->width + ch];
            if (!isfinite(v)) return -EINVAL;
            // Donor FMUL by -2^31 then FCVTZS (signed saturating, toward zero).
            if (v <= -1.0f) s->planes[ch * SPK_FRAMES + f] = INT32_MAX;
            else if (v >= 1.0f) s->planes[ch * SPK_FRAMES + f] = INT32_MIN;
            else s->planes[ch * SPK_FRAMES + f] = (int32_t)(v * -0x1p31f);
        }
    }
    int rc = render(s->core, s->planes, (int)s->active, 1.0f);
    if (rc) return rc;
    for (unsigned ch = 0; ch < 2; ++ch)
        for (size_t f = 0; f < SPK_FRAMES; ++f)
            output[2 * f + ch] = (float)s->core->output[ch * SPK_FRAMES + f] * -0x1p-31f;
    return 0;
}

int sheng_speaker_pcm_close(sheng_speaker_pcm **slot) {
    if (!slot) return -EINVAL;
    if (!*slot) return 0;
    int rc = sheng_speaker_close(&(*slot)->core);
    free(*slot);
    *slot = NULL;
    return rc;
}
