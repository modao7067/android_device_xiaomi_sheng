// Offline probe of the two exported static validators in the pinned donor ELF.
#include <stdbool.h>
#include <stdio.h>

#define OWNER "_ZN4aidl7android8hardware5audio6effect22OplusSpatializerEffect"
extern bool valid_mask(unsigned input, unsigned output)
    __asm__(OWNER "22isSupportedChannelMaskE20audio_channel_mask_tS5_");
extern bool valid_count(int input, int output)
    __asm__(OWNER "23isSupportedChannelCountEii");

int main(void) {
    // Native (not Java) positional masks, as used by the legacy effect ABI.
    static const struct {
        const char *name;
        unsigned input, output;
        bool expected_mask, expected_count;
    } cases[] = {
        { "stereo", 0x3, 0x3, true, true },
        { "quad", 0x33, 0x3, false, false },
        { "quad_side", 0x603, 0x3, false, false },
        { "5.1_back", 0x3f, 0x3, true, true },
        { "5.1_side", 0x60f, 0x3, false, true },
        { "7.1", 0x63f, 0x3, true, true },
        { "7.1.4", 0x2d63f, 0x3, true, true },
        { "5.1_to_quad", 0x3f, 0x33, false, false },
    };
    int failures = 0;
    for (unsigned i = 0; i < sizeof(cases) / sizeof(cases[0]); ++i) {
        unsigned in = cases[i].input, out = cases[i].output;
        bool mask = valid_mask(in, out);
        bool count = valid_count(__builtin_popcount(in), __builtin_popcount(out));
        printf("%-12s input=%#x output=%#x mask=%d count=%d\n", cases[i].name,
               in, out, mask, count);
        failures += mask != cases[i].expected_mask || count != cases[i].expected_count;
    }
    return failures != 0;
}
