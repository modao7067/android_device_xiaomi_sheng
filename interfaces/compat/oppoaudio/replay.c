#include "spatializer.h"

#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define CHECK(test) do { if (!(test)) { fprintf(stderr, "failed line %d: %s\n", __LINE__, #test); exit(1); } } while (0)

static void *asset(const char *path, size_t bytes) {
    FILE *file = fopen(path, "rb");
    void *data = malloc(bytes);
    CHECK(file && data && fread(data, 1, bytes, file) == bytes);
    CHECK(fgetc(file) == EOF && !ferror(file) && fclose(file) == 0);
    return data;
}

int main(int argc, char **argv) {
    unsigned channel = 0;
    if (argc == 2 && strlen(argv[1]) == 1 && argv[1][0] >= '0' && argv[1][0] <= '5') {
        channel = (unsigned)(argv[1][0] - '0');
    } else if (argc != 1) {
        return 2;
    }
    const char *names[] = {"hp-model", "hp-repeat", "hp-silence", "hp-only",
                           "impulse", "repeat", "silence", "default"};
    sheng_spat *s = NULL;
    char dummy = 0;
    CHECK(sheng_spat_open(&s, &dummy, 1, NULL, 0) == -EINVAL && !s);
    CHECK(sheng_spat_open(&s, NULL, 0, NULL, 1) == -EINVAL && !s);
    for (unsigned i = 0; i < sizeof(names)/sizeof(names[0]); ++i) {
        const int hp = i < 4, room = i != 3 && i != 7, silence = i == 2 || i == 6;
        void *params = hp ? asset("assets/data/HP_MUSIC_ANALOG.bin", SHENG_SPAT_HP_BYTES) : NULL;
        void *model = room ? asset("assets/data/SPAT_AUDIOX_ROOMMODEL_MUSIC.bin", SHENG_SPAT_ROOM_BYTES) : NULL;
        CHECK(!sheng_spat_open(&s, params, hp ? SHENG_SPAT_HP_BYTES : 0,
                               model, room ? SHENG_SPAT_ROOM_BYTES : 0));
        free(params);
        free(model);
        CHECK(sheng_spat_open(&s, NULL, 0, NULL, 0) == -EINVAL);
        char path[64];
        if (argc == 2) snprintf(path, sizeof(path), "channel-%u.pcm", channel);
        else snprintf(path, sizeof(path), "%s.pcm", names[i]);
        FILE *file = fopen(path, "wb");
        CHECK(file);
        for (int block = 0; block < 32; ++block) {
            int32_t input[SHENG_SPAT_INPUT_SAMPLES] = {0};
            int32_t guarded[SHENG_SPAT_OUTPUT_SAMPLES + 2] = {17, 23};
            int32_t *output = guarded + 1;
            guarded[SHENG_SPAT_OUTPUT_SAMPLES + 1] = 31;
            if (block == 4 && !silence) input[channel] = 1 << 24;
            if (block == 0) {
                CHECK(sheng_spat_process(s, input, SHENG_SPAT_INPUT_SAMPLES - 1, output,
                                         SHENG_SPAT_OUTPUT_SAMPLES) == -EINVAL);
                CHECK(sheng_spat_process(s, input, SHENG_SPAT_INPUT_SAMPLES, output,
                                         SHENG_SPAT_OUTPUT_SAMPLES - 1) == -EINVAL);
                CHECK(output[0] == 23);
            }
            if (i == 1) output = input; // verify overlapping buffers on hp-repeat
            CHECK(!sheng_spat_process(s, input, SHENG_SPAT_INPUT_SAMPLES, output,
                                      SHENG_SPAT_OUTPUT_SAMPLES));
            CHECK(guarded[0] == 17 && guarded[SHENG_SPAT_OUTPUT_SAMPLES + 1] == 31);
            CHECK(fwrite(output, sizeof(*output), SHENG_SPAT_OUTPUT_SAMPLES, file) == SHENG_SPAT_OUTPUT_SAMPLES);
        }
        CHECK(!fclose(file));
        CHECK(!sheng_spat_close(&s) && !s && !sheng_spat_close(&s));
        printf("%s: processed and closed\n", path);
        if (argc == 2) break;
    }
    return 0;
}
