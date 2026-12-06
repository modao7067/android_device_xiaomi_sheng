// Offline differential test. Only the fixture knows the private session layout.
// All reference loading, volume selection and rendering execute in the OEM ELF.
#include "speaker.h"
#include <errno.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define OEM "_ZN4aidl7android8hardware5audio6effect22OplusSpatializerEffect"
extern int room_open(void *) __asm__(OEM "20getMusicRoomModelSPKEv");
extern void room_close(void *) __asm__(OEM "30releaseMusicRoomModelBufferSPKEv");
extern int set_param(void *, int, unsigned, void *) __asm__(OEM "18setParamforSpeakerEijPv");
extern int load_profile(void *, void *, void *, int) __asm__(OEM "31oplus_algo_spat_audiox_loadparaEP20_oplus_algo_spat_objP17preproc_session_ti");
extern int render(void *, void *, int32_t *, int32_t *, int, int, float *) __asm__(OEM "20oplusAlgoSpatProcessEP20_oplus_algo_spat_objPiS7_iiPf");
extern int oplus_algo_spat_create_init_obj(void **, void *, void *, int);
extern void *oplus_algo_spat_get_aide_handle(void *);
extern int ncnn_model_close(void *);
#define CHECK(expr) do { if (!(expr)) { fprintf(stderr,"failed at %d: %s\n",__LINE__,#expr); exit(1); } } while (0)

static void store_int(unsigned char *base, size_t offset, int value) {
    memcpy(base + offset, &value, sizeof(value));
}

void compare_stream(const char *dir, unsigned index, float db, unsigned bank,
                    const int32_t *input, const int32_t *reference, size_t frames);

int main(int argc, char **argv) {
    if (argc != 4 && argc != 5) return 2;
    int frames = argc == 5 ? atoi(argv[4]) : 24 * SPK_FRAMES;
    if (frames < 0 || frames > 24 * SPK_FRAMES) return 2;
    static int32_t capture_in[24 * SPK_INPUT], capture_out[24 * SPK_OUTPUT];
    FILE *pcm = fdopen(3, "wb");
    CHECK(pcm);
    int index = atoi(argv[1]), bank = atoi(argv[2]);
    int slot = atoi(argv[3]); // -1 all, 0..3 individual, 4 silence
    const char *dir = "/odm/etc/spatializer";
    // Fixed ODM build. Model a quiescent music session after speaker selection.
    // No crossfade, Binder object, or framework processing in this harness.
    unsigned char *context = calloc(1, 0x52000);
    void *object = calloc(1, 4228368), *work = calloc(1, 1925088), *handle = NULL;
    CHECK(context && object && work);
    unsigned char *session = context + 0x3f8;
    context[601] = 1; // speaker support gate
    store_int(context, 1056, -1); // force index lookup, including zero
    store_int(session, 0x50000 + 2404, bank);
    float db = -9.0f;
    CHECK(!set_param(context, 0x100100be, sizeof(index), &index));
    CHECK(!set_param(context, 0x100100c2, sizeof(db), &db));
    int stored_index;
    float stored_db;
    memcpy(&stored_index, context + 1056, sizeof(stored_index));
    memcpy(&stored_db, context + 644, sizeof(stored_db));
    CHECK(stored_db == db && stored_index == index);
    CHECK(room_open(context) == 1);
    CHECK(!oplus_algo_spat_create_init_obj(&handle, object, work, 0) && handle);
    CHECK(!load_profile(context, handle, session, 0));
    // Verify that the factory actually read the five expected payloads.
    for (int i = 0; i < 5; ++i) {
        int bytes;
        memcpy(&bytes, session + 0x50940 + 4*i, sizeof(bytes));
        CHECK(bytes == 53208);
    }
    sheng_speaker_spatial *s = NULL;
    CHECK(sheng_speaker_open(&s, dir, 17, db, bank) == -EINVAL && !s);
    CHECK(sheng_speaker_open(&s, dir, index, NAN, bank) == -EINVAL && !s);
    CHECK(sheng_speaker_open(&s, "/absent-spatial-assets", index, db, bank) == -ENOENT && !s);
    CHECK(!sheng_speaker_open(&s, dir, index, db, bank));
    uint32_t rng = 1;
    int nonzero[2] = {0};
    for (int block = 0; block * SPK_FRAMES < frames; ++block) {
        int32_t input[SPK_INPUT], aliased[SPK_INPUT], expected[SPK_OUTPUT];
        int valid = frames - block * SPK_FRAMES;
        if (valid > SPK_FRAMES) valid = SPK_FRAMES;
        for (int i = 0; i < SPK_INPUT; ++i) {
            rng = 1664525u * rng + 1013904223u;
            input[i] = i < valid * 4 && block < 16 && (slot == -1 || slot == i % 4) ? (int)(rng >> 8) - 8388608 : 0;
        }
        if (argc == 5) memcpy(capture_in + block * SPK_INPUT, input, sizeof(input));
        memcpy(aliased, input, sizeof(input));
        float pose[8] = {0};
        CHECK(!render(context, handle, input, expected, 4, SPK_FRAMES, pose));
        CHECK(sheng_speaker_process(s, aliased, SPK_INPUT - 1, aliased, SPK_OUTPUT) == -EINVAL);
        CHECK(sheng_speaker_process(s, aliased, SPK_INPUT, aliased, SPK_OUTPUT - 1) == -EINVAL);
        CHECK(!sheng_speaker_process(s, aliased, SPK_INPUT, aliased, SPK_OUTPUT));
        for (int i = 0; i < SPK_OUTPUT; ++i) {
            if (expected[i] != aliased[i]) {
                fprintf(stderr,"index=%d bank=%d block=%d sample=%d expected=%d got=%d\n",
                        index, bank, block, i, expected[i], aliased[i]);
                return 1;
            }
            nonzero[i%2] += expected[i] != 0;
        }
        if (argc == 5) memcpy(capture_out + block * SPK_OUTPUT, expected, sizeof(expected));
        CHECK(fwrite(expected, 2 * sizeof(int32_t), valid, pcm) == (size_t)valid);
    }
    if (argc == 5) compare_stream(dir, index, db, bank, capture_in, capture_out, frames);
    if (argc == 4) CHECK((slot == 4) ? (!nonzero[0] && !nonzero[1]) : (nonzero[0] && nonzero[1]));
    CHECK(!sheng_speaker_close(&s) && !s && !sheng_speaker_close(&s));
    room_close(context);
    void *aide = oplus_algo_spat_get_aide_handle(handle);
    if (aide) CHECK(!ncnn_model_close(aide));
    free(object);
    free(work);
    free(context);
    return fclose(pcm) != 0;
}
