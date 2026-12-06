// SPDX-License-Identifier: Apache-2.0
#include <android/hardware/audio/7.1/IDevicesFactory.h>
#include <android/binder_auto_utils.h>
#include <android/binder_manager.h>
#include <fmq/EventFlag.h>
#include <fmq/MessageQueue.h>
#include <cstdio>
#include <cstring>
#include <ctime>

namespace hw = android::hardware;
namespace audio = hw::audio::V7_0;
namespace hal = hw::audio::V7_1;
namespace common = hw::audio::common::V7_0;
using audio::Result;
using android::sp;
constexpr unsigned frames = 480, frameBytes = 4;

// R2 generator supplies the transaction offset and OUTPUT enum at build time.
int allocateOutput() {
    auto clazz = AIBinder_Class_define("android.media.IAudioFlingerService", [](void* p){return p;},
            [](void*){}, [](AIBinder*, transaction_code_t, const AParcel*, AParcel*) -> binder_status_t {return STATUS_UNKNOWN_TRANSACTION;});
    ndk::SpAIBinder binder(AServiceManager_checkService("media.audio_flinger"));
    if (!binder.get() || !AIBinder_associateClass(binder.get(), clazz)) return 0;
    ndk::ScopedAParcel request, reply;
    ndk::ScopedAStatus status;
    int32_t id = 0;
    binder_status_t rc = AIBinder_prepareTransaction(binder.get(), request.getR());
    if (rc == STATUS_OK) rc = AParcel_writeInt32(request.get(), OUTPUT_USE);
    if (rc == STATUS_OK) rc = AIBinder_transact(binder.get(), FIRST_CALL_TRANSACTION + ALLOC_OFFSET,
                                                request.getR(), reply.getR(), 0);
    if (rc == STATUS_OK) rc = AParcel_readStatusHeader(reply.get(), status.getR());
    if (rc != STATUS_OK || !status.isOk()) {
        printf("allocate transport=%d exception=%d\n", rc, status.get() ? status.getExceptionCode() : -1);
        return 0;
    }
    return AParcel_readInt32(reply.get(), &id) == STATUS_OK && id > 0 && (id & 7) == OUTPUT_USE ? id : 0;
}

template<class T> bool transport(const char* stage, const hw::Return<T>& response) {
    if (response.isOk()) return true;
    printf("%s transport=%s\n", stage, response.description().c_str());
    return false;
}
bool result(const char* stage, Result r) {
    printf("%s result=%s code=%d\n", stage, audio::toString(r).c_str(), int(r));
    return r == Result::OK;
}
bool closeResult(const char* stage, const hw::Return<Result>& r) {
    return transport(stage, r) && result(stage, r);
}

template<class T> using Queue = hw::MessageQueue<T, hw::kSynchronizedReadWrite>;
using Command = audio::IStreamOut::WriteCommand;
using Reply = audio::IStreamOut::WriteStatus;

bool silentPeriod(const sp<hal::IStreamOut>& stream) {
    std::unique_ptr<Queue<Command>> commands;
    std::unique_ptr<Queue<uint8_t>> data;
    std::unique_ptr<Queue<Reply>> replies;
    auto prepare = stream->prepareForWriting(frameBytes, frames, [&](Result r, auto& c, auto& d, auto& s, int32_t tid) {
        if (!result("prepareForWriting", r)) return;
        printf("hal_writer_tid=%d\n", tid);
        commands = std::make_unique<Queue<Command>>(c, false);
        data = std::make_unique<Queue<uint8_t>>(d, false);
        replies = std::make_unique<Queue<Reply>>(s, false);
    });
    if (!transport("prepareForWriting", prepare) || !commands || !commands->isValid() ||
            !data->isValid() || !replies->isValid() || !data->getEventFlagWord()) return false;
    hw::EventFlag* flag = nullptr;
    if (hw::EventFlag::createEventFlag(data->getEventFlagWord(), &flag) != 0) return false;
    const uint8_t zero[frames * frameBytes]{};
    const Command cmd = Command::WRITE;
    uint32_t state = 0;
    const uint32_t full = uint32_t(audio::MessageQueueFlagBits::NOT_FULL);
    bool ok = data->write(zero, sizeof(zero)) && commands->write(&cmd);
    if (ok) {
        int rc = flag->wake(uint32_t(audio::MessageQueueFlagBits::NOT_EMPTY));
        if (!rc) rc = flag->wait(full, &state, 2000000000LL, true);
        printf("fmq_event_status=%d state=%u\n", rc, state);
        ok = rc == 0 && (state & full);
    }
    Reply reply{};
    ok = ok && replies->read(&reply) && reply.replyTo == cmd && result("WRITE", reply.retval);
    if (ok) {
        printf("zero_bytes_reported=%llu pal_start=requires_hal_evidence\n", (unsigned long long)reply.reply.written);
        ok = reply.reply.written == sizeof(zero);
    }
    hw::EventFlag::deleteEventFlag(&flag);
    return ok;
}

int main(int argc, char** argv) {
    setvbuf(stdout, nullptr, _IOLBF, 0);
    const bool write = argc == 2 && !strcmp(argv[1], "--silent-period");
    if (argc != 2 || (!write && strcmp(argv[1], "--open-only"))) {
        puts("usage: sheng-spatial-open --open-only | --silent-period");
        return 64;
    }
    const int io = allocateOutput();
    timespec start{};
    clock_gettime(CLOCK_MONOTONIC, &start);
    printf("monotonic=%lld.%09ld io=%d flag=SPATIALIZER expected_pal_type=27\n", (long long)start.tv_sec, start.tv_nsec, io);
    if (!io) return 1;
    auto factory = hal::IDevicesFactory::tryGetService("default");
    if (!factory || !factory->isRemote()) { puts("no remote HIDL 7.1 default factory"); return 2; }
    sp<hal::IDevice> device;
    auto openedDevice = factory->openDevice_7_1("primary", [&](Result r, auto& d) {
        if (result("openDevice_7_1", r)) device = d;
    });
    if (!transport("openDevice_7_1", openedDevice) || !device) return 3;
    common::DeviceAddress speaker{};
    speaker.deviceType = "AUDIO_DEVICE_OUT_SPEAKER";
    speaker.address.id("");
    common::AudioConfig config{};
    config.base.format = "AUDIO_FORMAT_PCM_16_BIT";
    config.base.channelMask = "AUDIO_CHANNEL_OUT_STEREO";
    config.base.sampleRateHz = 48000;
    common::SourceMetadata source{};
    source.tracks.resize(1);
    source.tracks[0].usage = "AUDIO_USAGE_MEDIA";
    source.tracks[0].contentType = "AUDIO_CONTENT_TYPE_MUSIC";
    source.tracks[0].channelMask = config.base.channelMask;
    source.tracks[0].gain = 0.f;
    sp<hal::IStreamOut> stream;
    auto opened = device->openOutputStream_7_1(io, speaker, config, {"AUDIO_OUTPUT_FLAG_SPATIALIZER"}, source,
            [&](Result r, auto& s, auto& suggested) {
                if (result("openOutputStream_7_1", r)) stream = s;
                else printf("suggested=%s\n", common::toString(suggested).c_str());
            });
    bool ok = transport("openOutputStream_7_1", opened) && stream;
    if (stream) {
        bool matches = false;
        auto props = stream->getAudioProperties([&](Result r, auto& p) {
            printf("properties=%s\n", common::toString(p).c_str());
            matches = result("getAudioProperties", r) && p == config.base;
        });
        ok = transport("getAudioProperties", props) && matches && ok;
        auto size = stream->getBufferSize(); // Qualcomm GetBufferSize logs the selected PAL type.
        if (transport("getBufferSize", size)) {
            uint64_t bytes = size;
            printf("buffer_bytes=%llu\n", (unsigned long long)bytes);
            ok = ok && bytes == frames * frameBytes;
        } else ok = false;
        if (ok && write) {
            ok = silentPeriod(stream);
            ok = closeResult("standby", stream->standby()) && ok;
        }
        ok = closeResult("stream.close", stream->close()) && ok;
        stream.clear();
    }
    ok = closeResult("device.close", device->close()) && ok;
    return ok ? 0 : 4;
}
