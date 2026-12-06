#include "stream.h"

#include <errno.h>
#include <stdlib.h>
#include <string.h>

enum { INPUT_CHANNELS = SPK_INPUT / SPK_FRAMES, OUTPUT_CHANNELS = SPK_OUTPUT / SPK_FRAMES };

struct sheng_speaker_stream {
    sheng_speaker_spatial *core;
    int32_t input[SPK_FRAMES][INPUT_CHANNELS];
    int32_t output[SPK_FRAMES][OUTPUT_CHANNELS]; // preceding block, initially silent
    size_t cursor; // input fill and output read advance together
    size_t queued; // one delay block after the first input, then decremented at EOS
    int eos;
    int error;
};

int sheng_speaker_stream_open(sheng_speaker_stream **slot, const char *asset_dir,
                              unsigned index, float volume_db, unsigned bank) {
    if (!slot || *slot) return -EINVAL;
    sheng_speaker_stream *s = calloc(1, sizeof(*s));
    if (!s) return -ENOMEM;
    int rc = sheng_speaker_open(&s->core, asset_dir, index, volume_db, bank);
    if (rc) {
        free(s);
        return rc;
    }
    *slot = s;
    return 0;
}

int sheng_speaker_stream_process(sheng_speaker_stream *s, const int32_t *input,
                                 size_t frames, int32_t *output, size_t capacity) {
    if (!s || capacity < frames || frames > SIZE_MAX / sizeof(s->input[0]) ||
        (frames && (!input || !output))) return -EINVAL;
    if (s->error) return s->error;
    if (s->eos) return -EPIPE;
    while (frames) {
        size_t n = SPK_FRAMES - s->cursor;
        if (n > frames) n = frames;
        memcpy(s->input[s->cursor], input, n * sizeof(s->input[0]));
        memcpy(output, s->output[s->cursor], n * sizeof(s->output[0]));
        input += n * INPUT_CHANNELS;
        output += n * OUTPUT_CHANNELS;
        s->cursor += n;
        frames -= n;
        s->queued = SPK_STREAM_DELAY_FRAMES;
        if (s->cursor == SPK_FRAMES) {
            s->error = sheng_speaker_process(s->core, s->input[0], SPK_INPUT,
                                             s->output[0], SPK_OUTPUT);
            if (s->error) return s->error;
            s->cursor = 0;
        }
    }
    return 0;
}

int sheng_speaker_stream_drain(sheng_speaker_stream *s, int32_t *output,
                               size_t capacity, size_t *written) {
    if (!written) return -EINVAL;
    *written = 0;
    if (!s || (capacity && !output)) return -EINVAL;
    if (s->error) return s->error;
    if (!s->eos && s->cursor) {
        // The suffix of the old output is still due. The consumed prefix can
        // hold all valid output from the zero-padded final block.
        memset(s->input[s->cursor], 0, (SPK_FRAMES - s->cursor) * sizeof(s->input[0]));
        s->error = sheng_speaker_process(s->core, s->input[0], SPK_INPUT,
                                         s->input[0], SPK_OUTPUT);
        if (s->error) return s->error;
        memcpy(s->output, s->input, s->cursor * sizeof(s->output[0]));
    }
    s->eos = 1;
    while (capacity && s->queued) {
        size_t n = SPK_FRAMES - s->cursor;
        if (n > s->queued) n = s->queued;
        if (n > capacity) n = capacity;
        memcpy(output, s->output[s->cursor], n * sizeof(s->output[0]));
        s->cursor = (s->cursor + n) % SPK_FRAMES;
        s->queued -= n;
        *written += n;
        output += n * OUTPUT_CHANNELS;
        capacity -= n;
    }
    return 0;
}

int sheng_speaker_stream_close(sheng_speaker_stream **slot) {
    if (!slot) return -EINVAL;
    sheng_speaker_stream *s = *slot;
    if (!s) return 0;
    *slot = NULL;
    int rc = sheng_speaker_close(&s->core);
    free(s);
    return rc;
}
