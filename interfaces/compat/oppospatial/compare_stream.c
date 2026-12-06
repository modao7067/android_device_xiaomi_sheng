// Offline only. Reference PCM comes from compare.c's independent OEM renderer.
#include "stream.h"

#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define CHECK(expr) do { if (!(expr)) { fprintf(stderr, "stream check %d: %s\n", __LINE__, #expr); exit(1); } } while (0)

void compare_stream(const char *dir, unsigned index, float db, unsigned bank,
                    const int32_t *input, const int32_t *reference, size_t frames) {
    static const size_t chunks[][5] = {{1}, {127}, {479}, {481}, {17, 1021, 256, 31, 997}};
    static const size_t drain_caps[] = {1, 67, 479, 481, 997};
    for (size_t test = 0; test < sizeof(chunks) / sizeof(chunks[0]); ++test) {
        size_t total = frames ? frames + SPK_STREAM_DELAY_FRAMES : 0;
        int32_t *actual = calloc((total + 1) * 2, sizeof(*actual));
        CHECK(actual);
        // Poison silence and the guard so missing writes cannot pass on startup.
        memset(actual, 0x55, (total + 1) * 2 * sizeof(*actual));
        sheng_speaker_stream *s = NULL;
        CHECK(!sheng_speaker_stream_open(&s, dir, index, db, bank));
        CHECK(!sheng_speaker_stream_process(s, NULL, 0, NULL, 0));
        for (size_t pos = 0, step = 0; pos < frames; ++step) {
            size_t n = chunks[test][test == 4 ? step % 5 : 0];
            if (n > frames - pos) n = frames - pos;
            CHECK(sheng_speaker_stream_process(s, input + pos*4, n, actual + pos*2, n-1) == -EINVAL);
            if (test == 4) {
                int32_t alias[1021 * 4];
                memcpy(alias, input + pos*4, n*4*sizeof(*alias));
                CHECK(!sheng_speaker_stream_process(s, alias, n, alias, n));
                memcpy(actual + pos*2, alias, n*2*sizeof(*alias));
            } else {
                CHECK(!sheng_speaker_stream_process(s, input + pos*4, n, actual + pos*2, n));
            }
            pos += n;
        }
        size_t pos = frames, written;
        CHECK(!sheng_speaker_stream_drain(s, NULL, 0, &written) && written == 0);
        CHECK(sheng_speaker_stream_process(s, input, 1, actual, 1) == -EPIPE);
        int32_t tail[997 * 2];
        for (;;) {
            size_t cap = drain_caps[test];
            CHECK(!sheng_speaker_stream_drain(s, tail, cap, &written));
            CHECK(written <= cap && written <= total - pos);
            if (!written) break;
            memcpy(actual + pos*2, tail, written*2*sizeof(*tail));
            pos += written;
        }
        CHECK(pos == total);
        CHECK(!sheng_speaker_stream_drain(s, tail, 1, &written) && !written);
        for (size_t i = 0; i < total*2; ++i) {
            int32_t want = i < SPK_STREAM_DELAY_FRAMES*2 ? 0 : reference[i - SPK_STREAM_DELAY_FRAMES*2];
            if (want != actual[i]) {
                fprintf(stderr,"frames=%zu schedule=%zu sample=%zu expected=%d got=%d\n",frames,test,i,want,actual[i]);
                exit(1);
            }
        }
        CHECK(actual[total*2] == 0x55555555);
        CHECK(!sheng_speaker_stream_close(&s) && !s && !sheng_speaker_stream_close(&s));
        free(actual);
    }
    fprintf(stderr, "PASS stream frames=%zu schedules=5 index=%u bank=%u\n", frames, index, bank);
}
