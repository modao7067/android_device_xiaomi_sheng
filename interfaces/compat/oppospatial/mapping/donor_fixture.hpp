#pragma once
// Offline test of the pinned donor, not an Android effect implementation.
#include <aidl/android/media/audio/common/AudioConfig.h>
#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <dlfcn.h>
using namespace aidl::android::media::audio::common;
// Parameter::Common is two ints followed by the two generated AudioConfigs.
struct Common {
  int session, io;
  AudioConfig input, output;
};
struct Status {
  int status, consumed, produced;
};
#define O "_ZN4aidl7android8hardware5audio6effect22OplusSpatializerEffect"
extern "C" void construct(void *, size_t,
                          const Common &) asm(O "C1EmRKNS3_9Parameter6CommonE");
extern "C" void destroy(void *) asm(O "D1Ev");
extern "C" bool
valid(unsigned,
      unsigned) asm(O "22isSupportedChannelMaskE20audio_channel_mask_tS5_");
extern "C" void device(void *, int) asm(O "9setDeviceE15audio_devices_t");
extern "C" int param(void *, int, unsigned, void *) asm(O "8setParamEijPv");
extern "C" int enable(void *) asm(O "6enableEv");
extern "C" int level(void *, int) asm(
    O
    "22setSpatializationLevelENS0_5media5audio6common14Spatialization5LevelE");
extern "C" Status process(void *, float *, float *,
                          int) asm(O "14processforAidlEPfS5_i");

static void *construct_pcm(int mask) {
  Common c{};
  c.session = 1;
  c.io = 1;
  for (auto *cfg : {&c.input, &c.output}) {
    cfg->base.sampleRate = 48000;
    cfg->frameCount = 480;
    cfg->base.channelMask.set<AudioChannelLayout::layoutMask>(
        cfg == &c.input ? mask : 3);
    cfg->base.format.type = AudioFormatType::PCM;
    cfg->base.format.pcm = PcmType::FLOAT_32_BIT;
  }

  if (sizeof(AudioConfig) != 152)
    abort(); // input/output fields in process are 152 bytes apart
  void *ctx = calloc(1, 0x60000);
  if (!ctx) abort();
  construct(ctx, 1, c);
  return ctx;
}

extern "C" int __android_log_print(int, const char *tag, const char *fmt, ...) {
  va_list ap;
  va_start(ap, fmt);
  fprintf(stderr, "%s: ", tag);
  int n = vfprintf(stderr, fmt, ap);
  fputc('\n', stderr);
  va_end(ap);
  return n;
}
// QEMU Linux has memfd but no Android ashmem device. Only FMQ allocation.
#include <sys/mman.h>
#include <sys/syscall.h>
#include <unistd.h>
extern "C" int ashmem_create_region(const char *name, size_t bytes) {
  int fd = syscall(SYS_memfd_create, name ? name : "pcm-fmq", 1);
  if (fd >= 0 && ftruncate(fd, bytes)) {
    close(fd);
    return -1;
  }
  return fd;
}
extern "C" int ashmem_set_prot_region(int, int prot) {
  return prot == (PROT_READ | PROT_WRITE) ? 0 : -1;
}
