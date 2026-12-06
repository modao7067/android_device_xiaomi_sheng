// Offline client of the unmodified upstream AELI. The schedule has one ASCII
// character per input block: '-' bypasses Cure, '0'..'2' select a preset.
#include <stddef.h>
#include <stdint.h>
#ifdef SHENG_CURE_PRODUCT_TEST
#include <hardware/audio_effect.h>
#else
#include "essential.h"
#endif
#include "ViPER4Android.h"
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <dlfcn.h>
#include <grp.h>
#include <sys/prctl.h>
#include <unistd.h>

static void check(bool ok, const char *what) {
    if (!ok) { fprintf(stderr, "failed: %s\n", what); exit(1); }
}

static void command(effect_handle_t h, unsigned id, void *arg = nullptr, unsigned size = 0) {
    int status = -1;
    unsigned count = sizeof(status);
    check(!(*h)->command(h, id, size, arg, &count, &status) &&
          count == sizeof(status) && status == 0, "command/reply");
}

static void parameter(effect_handle_t h, int id, int value) {
    struct Packet { int status, psize, vsize, key, value; } packet{0, 4, 4, id, value};
    static_assert(sizeof(packet) == sizeof(effect_param_t) + 8);
    command(h, EFFECT_CMD_SET_PARAM, &packet, sizeof(packet));
    fprintf(stderr, "SET_PARAM %d %d OK\n", id, value);
}

constexpr size_t frames = 1920;
static void disabled(effect_handle_t h, audio_buffer_t &in, audio_buffer_t &out) {
    float sentinel[2 * frames];
    memset(sentinel, 0x55, sizeof(sentinel));
    memcpy(out.raw, sentinel, sizeof(sentinel));
    check((*h)->process(h, &in, &out) == -ENODATA &&
          !memcmp(out.raw, sentinel, sizeof(sentinel)), "disabled/sentinel");
}

#ifdef SHENG_CURE_PRODUCT_TEST
#include "../product_checks.h"
#endif

int main(int argc, char **argv) {
    check(argc == 3 && argv[2][0], "replay driver.so schedule");
    if (!geteuid()) check(!setgroups(0, nullptr) && !setgid(65534) && !setuid(65534), "drop uid");
    check(!prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0), "no new privileges");
    void *so = dlopen(argv[1], RTLD_NOW | RTLD_LOCAL);
    if (!so) { fprintf(stderr, "%s\n", dlerror()); return 1; }
    auto lib = static_cast<audio_effect_library_t *>(dlsym(so, AUDIO_EFFECT_LIBRARY_INFO_SYM_AS_STR));
    check(lib && lib->tag == AUDIO_EFFECT_LIBRARY_TAG && lib->version == EFFECT_LIBRARY_API_VERSION, "AELI");
#ifdef SHENG_CURE_PRODUCT_TEST
    const effect_uuid_t uuid{0x1cb8702a,0x68e8,0x4e11,0x9f0a,{0x5d,0x0c,0x08,0xf9,0xa5,0xb7}};
#else
    const effect_uuid_t uuid{0x90380da3, 0x8536, 0x4744, 0xa6a3, {0x57,0x31,0x97,0x0e,0x64,0x0f}};
#endif
    effect_handle_t h{};
    check(!lib->create_effect(&uuid, 1, 1, &h) && h, "create");
    command(h, EFFECT_CMD_INIT);
    effect_config_t cfg{};
    cfg.inputCfg.mask = EFFECT_CONFIG_SMP_RATE | EFFECT_CONFIG_CHANNELS | EFFECT_CONFIG_FORMAT |
                        EFFECT_CONFIG_ACC_MODE | EFFECT_CONFIG_BUFFER;
    cfg.inputCfg.samplingRate = 48000;
    cfg.inputCfg.channels = AUDIO_CHANNEL_OUT_STEREO;
    cfg.inputCfg.format = AUDIO_FORMAT_PCM_FLOAT;
    cfg.inputCfg.buffer.frameCount = frames;
    cfg.inputCfg.accessMode = EFFECT_BUFFER_ACCESS_READ;
    cfg.outputCfg = cfg.inputCfg;
    cfg.outputCfg.accessMode = EFFECT_BUFFER_ACCESS_WRITE;
    command(h, EFFECT_CMD_SET_CONFIG, &cfg, sizeof(cfg));
    effect_config_t actual{};
    unsigned bytes = sizeof(actual);
    check(!(*h)->command(h, EFFECT_CMD_GET_CONFIG, 0, nullptr, &bytes, &actual) &&
          bytes == sizeof(cfg) && !memcmp(&actual, &cfg, bytes), "config readback");
    float input[2 * frames]{}, output[2 * frames];
    audio_buffer_t in{}, out{};
    in.f32 = input; out.f32 = output; in.frameCount = out.frameCount = frames;
#ifdef SHENG_CURE_PRODUCT_TEST
    productChecks(lib, h, uuid, cfg, in, out);
#endif
    disabled(h, in, out);
    command(h, EFFECT_CMD_ENABLE);
    char last = 0, preset = 0;
    for (const char *mode = argv[2]; *mode; ++mode) {
#ifdef SHENG_CURE_PRODUCT_TEST
        if ((mode - argv[2]) % 8 == 0) {
            EndpointRequest current{};
            current.generation = token(h);
            check(!attest(h, current), "renew static replay endpoint during playback");
        }
#endif
        if (*mode != last) {
            check(*mode == '-' || (*mode >= '0' && *mode <= '2'), "mode");
            if (*mode != '-' && *mode != preset) {
                parameter(h, PARAM_CURE_CROSS_FEED_STRENGTH, *mode - '0');
                preset = *mode;
            }
            parameter(h, PARAM_CURE_CROSS_FEED_ENABLED, *mode != '-');
            last = *mode;
        }
        check(fread(input, 1, sizeof(input), stdin) == sizeof(input), "read block");
        memset(output, 0xff, sizeof(output));
        check(!(*h)->process(h, &in, &out) && out.frameCount == frames, "process");
        check(fwrite(output, 1, sizeof(output), stdout) == sizeof(output), "write block");
    }
    check(fgetc(stdin) == EOF && !ferror(stdin), "input end");
    command(h, EFFECT_CMD_DISABLE);
    disabled(h, in, out);
    check(!lib->release_effect(h) && !dlclose(so) && !fflush(stdout), "close");
    fprintf(stderr, "blocks=%zu frames_per_block=%zu uid=%u disable/release OK\n", strlen(argv[2]), frames, getuid());
}
