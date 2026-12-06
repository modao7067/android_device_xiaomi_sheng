#include <dlfcn.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <grp.h>
#include <sys/prctl.h>
#include <unistd.h>
#include "essential.h"
#include "ViPER4Android.h"

static constexpr size_t frames = 1920;
static constexpr effect_uuid_t uuid = {0x90380da3, 0x8536, 0x4744, 0xa6a3, {0x57,0x31,0x97,0x0e,0x64,0x0f}};
static void require(bool ok, const char *operation) {
    if (!ok) { fprintf(stderr, "failed %s\n", operation); exit(1); }
}
static void command(effect_handle_t h, uint32_t code, void *data = nullptr, uint32_t size = 0) {
    int32_t status = -1;
    uint32_t n = sizeof(status);
    int rc = (*h)->command(h, code, size, data, &n, &status);
    fprintf(stderr, "cmd=%u transport=%d reply=%d size=%u\n", code, rc, status, n);
    require(rc == 0 && status == 0 && n == sizeof(status), "command");
}
static void checkDisabled(effect_handle_t h, audio_buffer_t *in, audio_buffer_t *out) {
    float sentinel[frames * 2];
    memset(sentinel, 0x55, sizeof(sentinel));
    memcpy(out->raw, sentinel, sizeof(sentinel));
    int rc = (*h)->process(h, in, out);
    bool untouched = memcmp(sentinel, out->raw, sizeof(sentinel)) == 0;
    fprintf(stderr, "disabled process=%d untouched=%d\n", rc, untouched);
    require(rc == -ENODATA && untouched, "disabled process");
}
static int64_t nowNs() {
    timespec t;
    require(clock_gettime(CLOCK_MONOTONIC, &t) == 0, "clock");
    return (int64_t)t.tv_sec * 1000000000 + t.tv_nsec;
}
int main(int argc, char **argv) {
    require(argc == 3 && (!strcmp(argv[2], "0") || !strcmp(argv[2], "1")), "usage: replay driver.so 0|1 <in.f32 >out.f32");
    if (geteuid() == 0) {
        require(setgroups(0, nullptr) == 0 && setgid(2000) == 0 && setuid(2000) == 0,
                "drop adb root before loading the DSP");
    }
    require(prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) == 0 && geteuid() != 0, "unprivileged DSP");
    fprintf(stderr, "replay uid=%u gid=%u no_new_privs=1\n", getuid(), getgid());
    void *so = dlopen(argv[1], RTLD_NOW | RTLD_LOCAL);
    if (!so) { fprintf(stderr, "%s\n", dlerror()); return 1; }
    auto lib = (audio_effect_library_t *)dlsym(so, AUDIO_EFFECT_LIBRARY_INFO_SYM_AS_STR);
    require(lib && lib->tag == AUDIO_EFFECT_LIBRARY_TAG && lib->version == EFFECT_LIBRARY_API_VERSION, "AELI");
    effect_descriptor_t desc{}, inst{};
    require(lib->get_descriptor(&uuid, &desc) == 0, "library descriptor");
    effect_handle_t h = nullptr;
    require(lib->create_effect(&uuid, 1, 1, &h) == 0 && h, "create");
    require((*h)->get_descriptor(h, &inst) == 0 && !memcmp(&desc, &inst, sizeof(inst)) && !memcmp(&uuid, &inst.uuid, sizeof(uuid)), "instance descriptor");
    fprintf(stderr, "AELI=%x library_api=%x control_api=%x name=%s implementor=%s\n", lib->tag, lib->version, desc.apiVersion, desc.name, desc.implementor);
    command(h, EFFECT_CMD_INIT);
    effect_config_t cfg{};
    cfg.inputCfg.mask = EFFECT_CONFIG_ALL & ~EFFECT_CONFIG_PROVIDER;
    cfg.inputCfg.samplingRate = 48000;
    cfg.inputCfg.channels = AUDIO_CHANNEL_OUT_STEREO;
    cfg.inputCfg.format = AUDIO_FORMAT_PCM_FLOAT;
    cfg.inputCfg.buffer.frameCount = frames;
    cfg.inputCfg.accessMode = EFFECT_BUFFER_ACCESS_READ;
    cfg.outputCfg = cfg.inputCfg;
    cfg.outputCfg.accessMode = EFFECT_BUFFER_ACCESS_WRITE;
    command(h, EFFECT_CMD_SET_CONFIG, &cfg, sizeof(cfg));
    effect_config_t actual{};
    uint32_t bytes = sizeof(actual);
    require((*h)->command(h, EFFECT_CMD_GET_CONFIG, 0, nullptr, &bytes, &actual) == 0 && bytes == sizeof(actual) && !memcmp(&actual, &cfg, bytes), "read config");
    fprintf(stderr, "GET_CONFIG matched bytes=%u rate=%u frames=%zu format=%u mask=%x\n", bytes, actual.inputCfg.samplingRate, actual.inputCfg.buffer.frameCount, actual.inputCfg.format, actual.inputCfg.channels);
    float input[frames*2], output[frames*2];
    audio_buffer_t in{}, out{};
    in.f32 = input; out.f32 = output; in.frameCount = out.frameCount = frames;
    require(fread(input, 1, sizeof(input), stdin) == sizeof(input), "first block");
    checkDisabled(h, &in, &out);
    command(h, EFFECT_CMD_ENABLE);
    struct { int32_t status; uint32_t psize, vsize; int32_t id, value; } param{0, 4, 4, PARAM_SPEAKER_OPTIMIZATION, atoi(argv[2])};
    static_assert(sizeof(param) == sizeof(effect_param_t)+8);
    fprintf(stderr, "SET_PARAM id=%d value=%d bytes=%zu\n", param.id, param.value, sizeof(param));
    command(h, EFFECT_CMD_SET_PARAM, &param, sizeof(param));
#ifdef SHENG_VIPER_READBACK
    auto result = param;
    result.value = -1;
    bytes = sizeof(result);
    require((*h)->command(h, EFFECT_CMD_GET_PARAM, sizeof(param)-sizeof(param.value), &param,
                          &bytes, &result) == 0 && bytes == sizeof(result) && result.status == 0 &&
            result.psize == 4 && result.vsize == 4 && result.id == param.id && result.value == param.value,
            "read back speaker correction");
#endif
    size_t blocks = 0;
    int64_t ns = 0;
    for (;;) {
        memset(output, 0xff, sizeof(output)); // NaNs expose any unwritten sample in the host checks.
        auto start = nowNs();
        int rc = (*h)->process(h, &in, &out);
        ns += nowNs() - start;
        require(rc == 0 && out.frameCount == frames, "process");
        require(fwrite(output, 1, sizeof(output), stdout) == sizeof(output), "write");
        ++blocks;
        size_t count = fread(input, 1, sizeof(input), stdin);
        if (!count && feof(stdin) && !ferror(stdin)) break;
        require(count == sizeof(input), "partial block or read error");
    }
    command(h, EFFECT_CMD_DISABLE);
    checkDisabled(h, &in, &out);
    require(lib->release_effect(h) == 0, "release");
    require(dlclose(so) == 0 && fflush(stdout) == 0, "close");
    fprintf(stderr, "release=0 blocks=%zu processed_frames=%zu process_rc=0 process_ns=%lld\n", blocks, blocks*frames, (long long)ns);
}
