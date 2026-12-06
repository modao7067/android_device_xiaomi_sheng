#include <algorithm>
#include <utility>
// Additional checks for the sheng product module, using platform ABI headers.
static void route(effect_handle_t h, uint32_t device) {
  check(!(*h)->command(h, EFFECT_CMD_SET_DEVICE, sizeof(device), &device,
                       nullptr, nullptr),
        "set route");
}
static void reset(effect_handle_t h) {
  check(!(*h)->command(h, EFFECT_CMD_RESET, 0, nullptr, nullptr, nullptr),
        "reset");
}
static int readParam(effect_handle_t h, int key) {
  int request[]{0, 4, 4, key}, reply[5]{};
  unsigned n = sizeof(reply);
  check(!(*h)->command(h, EFFECT_CMD_GET_PARAM, sizeof(request), request, &n,
                       reply) &&
            n == sizeof(reply) && !memcmp(request, reply, sizeof(request)),
        "get param");
  return reply[4];
}
// Match AudioEffect.setParameter(byte[], byte[]) with a 4-byte key and
// 32-byte, native-endian value. Keep the client independent of endpoint.h.
struct EndpointRequest {
  int32_t status = 0, psize = 4, vsize = 32, key = 0x53484301;
  int32_t version = 1, generation, count = 1, type = 0x80;
  int32_t category = 0, cod = 0x0404, high = 0x123456, low = 0x789abc;
};
static_assert(sizeof(EndpointRequest) == 48);
static int token(effect_handle_t h) { return readParam(h, 0x53484302); }
static int attest(effect_handle_t h, EndpointRequest proof) {
  unsigned n = sizeof(int);
  int status = -1;
  check(!(*h)->command(h, EFFECT_CMD_SET_PARAM, sizeof(proof), &proof, &n,
                       &status) &&
            n == sizeof(status),
        "endpoint reply");
  return status;
}
static void endpointChecks(effect_handle_t h, effect_config_t cfg,
                           audio_buffer_t& in, audio_buffer_t& out) {
  constexpr uint32_t generic = AUDIO_DEVICE_OUT_BLUETOOTH_A2DP;
  auto approve = [&]() {
    EndpointRequest p{};
    p.generation = token(h);
    check(p.generation && !attest(h, p), "authenticated generic A2DP");
    return p;
  };
  route(h, generic);
  EndpointRequest p = approve();
  for (auto pair :
       {std::pair<int, int>{0, 0x0404}, {0, 0x0418}, {3, 0}, {3, 0x0418}}) {
    p.category = pair.first;
    p.cod = pair.second;
    check(!attest(h, p) && !(*h)->process(h, &in, &out),
          "renew verified endpoint");
  }
  for (int i = 0; i < 15; ++i) {
    auto bad = approve();
    switch (i) {
      case 0:
        bad.version = 0;
        break;
      case 1:
        bad.generation = 0;
        break;
      case 2:
        bad.count = 2;
        break;
      case 3:
        bad.type = AUDIO_DEVICE_OUT_BLUETOOTH_A2DP_SPEAKER;
        break;
      case 4:
        bad.category = 2;
        break;
      case 5:
        bad.cod = 0;
        break;
      case 6:
        bad.cod = 0x0414;
        break;
      case 7:
        bad.cod = 0x0408;
        break;
      case 8:
        bad.high = bad.low = 0;
        break;
      case 9:
        bad.high = bad.low = 0xffffff;
        break;
      case 10:
        bad.high = 0x020000;
        bad.low = 0;
        break;
      case 11:
        bad.low = 0x1000000;
        break;
      case 12:
        ++bad.low;
        break;  // New address requires explicit revocation.
      case 13:
        bad.category = 3;
        bad.cod = 0x0414;
        break;
      case 14:
        bad.category = 1;
        break;
    }
    check(attest(h, bad) == -EINVAL, "reject invalid endpoint");
    disabled(h, in, out);
  }
  for (int i = 0; i < 7; ++i) {
    auto old = approve();
    switch (i) {
      case 0:
        route(h, generic);
        break;
      case 1:
        parameter(h, 0x53484301, 0);
        break;
      case 2:
        reset(h);
        break;
      case 3:
        command(h, EFFECT_CMD_DISABLE);
        command(h, EFFECT_CMD_ENABLE);
        break;
      case 4:
        command(h, EFFECT_CMD_SET_CONFIG, &cfg, sizeof(cfg));
        break;
      case 5:
        sleep(4);
        break;
      case 6:
        command(h, EFFECT_CMD_INIT);
        command(h, EFFECT_CMD_SET_CONFIG, &cfg, sizeof(cfg));
        command(h, EFFECT_CMD_ENABLE);
        route(h, generic);
        break;
    }
    disabled(h, in, out);
    check(old.generation != token(h) && attest(h, old) == -EINVAL,
          "reject stale proof");
  }
  auto malformed = approve();
  malformed.vsize = 28;
  unsigned capacity = sizeof(int);
  int status = -1;
  check((*h)->command(h, EFFECT_CMD_SET_PARAM, sizeof(malformed), &malformed,
                      &capacity, &status) == -EINVAL,
        "malformed packet");
  disabled(h, in, out);
  for (uint32_t device : {uint32_t(AUDIO_DEVICE_OUT_SPEAKER),
                          uint32_t(AUDIO_DEVICE_OUT_BLUETOOTH_A2DP_SPEAKER),
                          uint32_t(AUDIO_DEVICE_OUT_BLUETOOTH_SCO),
                          generic | AUDIO_DEVICE_OUT_SPEAKER}) {
    auto old = approve();
    route(h, device);
    check(!token(h) && attest(h, old) == -EINVAL, "reject non-headphone route");
    disabled(h, in, out);
    route(h, generic);
  }
  fprintf(stderr,
          "generic A2DP: 4 classifications, 15 negative proofs, 7 revocations, "
          "4 blocked routes OK\n");
}
static void productChecks(audio_effect_library_t* lib, effect_handle_t h,
                          const effect_uuid_t& uuid, effect_config_t cfg,
                          audio_buffer_t& in, audio_buffer_t& out) {
  effect_descriptor_t desc{}, inst{};
  check(!lib->get_descriptor(&uuid, &desc) && !(*h)->get_descriptor(h, &inst) &&
            !memcmp(&inst, &desc, sizeof(desc)) &&
            !memcmp(&desc.uuid, &uuid, sizeof(uuid)) &&
            (desc.flags & EFFECT_FLAG_DEVICE_IND) &&
            !strcmp(desc.name, "ViPER Cure headphone crossfeed"),
        "descriptor");
  effect_uuid_t speaker{
      0x90380da3, 0x8536, 0x4744, 0xa6a3, {0x57, 0x31, 0x97, 0x0e, 0x64, 0x0f}};
  effect_handle_t wrong{};
  check(lib->get_descriptor(&speaker, &desc) == -ENOENT &&
            lib->create_effect(&speaker, 1, 1, &wrong) == -ENOENT && !wrong,
        "speaker UUID");
  int status;
  unsigned bytes = sizeof(status);
  for (int k = 0; k < 4; ++k) {
    auto bad = cfg;
    if (k == 0) bad.inputCfg.samplingRate = 44100;
    if (k == 1) bad.outputCfg.channels = AUDIO_CHANNEL_OUT_5POINT1;
    if (k == 2) bad.inputCfg.format = AUDIO_FORMAT_PCM_16_BIT;
    if (k == 3) bad.outputCfg.accessMode = EFFECT_BUFFER_ACCESS_READ;
    check((*h)->command(h, EFFECT_CMD_SET_CONFIG, sizeof(bad), &bad, &bytes,
                        &status) == -EINVAL,
          "reject config");
  }
  for (auto pair : {std::pair<int, int>{65544, 1},
                    {65545, 4},
                    {65603, 1},
                    {65581, 2},
                    {65582, 3},
                    {65582, -1}}) {
    int req[]{0, 4, 4, pair.first, pair.second};
    check((*h)->command(h, EFFECT_CMD_SET_PARAM, sizeof(req), req, &bytes,
                        &status) == -EINVAL,
          "reject parameter");
  }
  check(readParam(h, 65581) == 0 && readParam(h, 65582) == 2,
        "initial controls");
  parameter(h, 65582, 0);
  parameter(h, 65581, 1);
  check(readParam(h, 65581) == 1 && readParam(h, 65582) == 0,
        "control readback");
  command(h, EFFECT_CMD_ENABLE);
  disabled(h, in, out);
  for (uint32_t dev :
       {AUDIO_DEVICE_OUT_SPEAKER, AUDIO_DEVICE_OUT_BLUETOOTH_A2DP,
        AUDIO_DEVICE_OUT_BLUETOOTH_A2DP_SPEAKER}) {
    route(h, dev);
    disabled(h, in, out);
  }
  route(h, AUDIO_DEVICE_OUT_BLUETOOTH_A2DP_HEADPHONES);
  in.f32[0] = .125f;
  check(!(*h)->process(h, &in, &out), "headphone write");
  float first[frames * 2];
  memcpy(first, out.raw, sizeof(first));
  check(first[511] != 0.f, "headphone crossfeed");
  route(h, AUDIO_DEVICE_OUT_SPEAKER);
  disabled(h, in, out);
  route(h, AUDIO_DEVICE_OUT_WIRED_HEADPHONE);
  check(!(*h)->process(h, &in, &out) && !memcmp(first, out.raw, sizeof(first)),
        "route return fresh history");
  reset(h);
  auto acc = cfg;
  acc.outputCfg.accessMode = EFFECT_BUFFER_ACCESS_ACCUMULATE;
  command(h, EFFECT_CMD_SET_CONFIG, &acc, sizeof(acc));
  std::fill_n(out.f32, frames * 2, 0.125f);
  check(!(*h)->process(h, &in, &out), "accumulate");
  for (size_t i = 0; i < frames * 2; ++i)
    check(out.f32[i] == 0.125f + first[i], "accumulated sample");
  command(h, EFFECT_CMD_SET_CONFIG, &cfg, sizeof(cfg));
  for (uint32_t dev :
       {AUDIO_DEVICE_OUT_USB_HEADSET, AUDIO_DEVICE_OUT_BLE_HEADSET,
        AUDIO_DEVICE_OUT_WIRED_HEADSET}) {
    route(h, dev);
    check(
        !(*h)->process(h, &in, &out) && !memcmp(first, out.raw, sizeof(first)),
        "headset route");
  }
  // Join two disjoint callbacks; compare with an in-place 4096-frame callback.
  float src[8192]{}, split[8192]{};
  src[0] = .125f;
  src[1] = -.25f;
  src[4096] = -.125f;
  reset(h);
  audio_buffer_t small{}, target{};
  small.frameCount = target.frameCount = 1;
  small.f32 = src;
  target.f32 = split;
  check(!(*h)->process(h, &small, &target), "one frame");
  small.frameCount = target.frameCount = 4095;
  small.f32 = src + 2;
  target.f32 = split + 2;
  check(!(*h)->process(h, &small, &target), "4095 frames");
  reset(h);
  small.frameCount = 4097;
  small.f32 = src;
  check((*h)->process(h, &small, &small) == -EINVAL, "oversized block");
  small.frameCount = 4096;
  check(!(*h)->process(h, &small, &small) && !memcmp(src, split, sizeof(src)),
        "in-place 4096 frames");
  endpointChecks(h, cfg, in, out);
  effect_handle_t other{};
  check(!lib->create_effect(&uuid, 2, 1, &other), "second Cure instance");
  command(other, EFFECT_CMD_INIT);
  command(other, EFFECT_CMD_SET_CONFIG, &cfg, sizeof(cfg));
  route(other, AUDIO_DEVICE_OUT_BLUETOOTH_A2DP);
  EndpointRequest stale{};
  stale.generation = token(h);
  check(stale.generation && token(other) && attest(other, stale) == -EINVAL,
        "reject token from different instance");
  check(!lib->release_effect(other), "release second instance");
  command(h, EFFECT_CMD_INIT);
  command(h, EFFECT_CMD_SET_CONFIG, &cfg, sizeof(cfg));
  route(h, AUDIO_DEVICE_OUT_BLUETOOTH_A2DP);
  EndpointRequest proof{};
  proof.generation = token(h);
  check(proof.generation && !attest(h, proof), "authenticate complete PCM run");
}
