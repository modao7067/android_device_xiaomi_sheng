# sheng stationary OPPO speaker effect

This offline arm64 library implements the legacy `audio_effect_library_t` v3 factory. `AELI` creates one renderer per `AUDIO_SESSION_OUTPUT_STAGE` handle. The type is `FX_IID_SPATIALIZER`; the sheng implementation UUID is `d82572da-6b88-48c9-a2f2-3a4861713f86`.

## Android 16 control path

A caller with `MODIFY_DEFAULT_AUDIO_EFFECTS` can send implementation-defined bytes using the privileged `Spatializer.setEffectParameter(int, byte[])` system API. `AudioService.setSpatializerParameter` forwards to `SpatializerHelper`, which calls `ISpatializer.setParameter`. The native service needs a live `mEngine`. Its `setEffectParameter_l` constructs an `effect_param_t` with `psize=4`, the key at `data[0..3]`, and `vsize` bytes at `data+4`. `AudioEffect::setParameter` issues `EFFECT_CMD_SET_PARAM` and reads the 32-bit command reply. The legacy HIDL path forwards this frame to the selected effect. The Java method returns void and supplies no confirmation of PCM processing. [Spatializer.java](https://android.googlesource.com/platform/frameworks/base/+/refs/tags/android-16.0.0_r1/media/java/android/media/Spatializer.java) · [SpatializerHelper.java](https://android.googlesource.com/platform/frameworks/base/+/refs/tags/android-16.0.0_r1/services/core/java/com/android/server/audio/SpatializerHelper.java) · [Spatializer.h](https://android.googlesource.com/platform/frameworks/av/+/refs/tags/android-16.0.0_r1/services/audiopolicy/service/Spatializer.h) · [AudioEffect.cpp](https://android.googlesource.com/platform/frameworks/av/+/refs/tags/android-16.0.0_r1/media/libaudioclient/AudioEffect.cpp)

`attachOutput` creates an output-stage engine for the selected implementation UUID. With active tracks and a non-NONE level, `checkEngineState_l` requests enable and then sends LEVEL. AudioFlinger delivers the HAL ENABLE during its state transition. With no active tracks or level NONE, the service sends NONE then requests disable. Attach checks the engine state before notifying `onOutputChanged`, and recreating the engine on the same output may omit that notification. The service does not cache or replay custom parameters across attachment. A sheng integration needs a privileged producer that identifies this implementation, supplies current tuning for each fresh engine and updates or revokes it when the mapping changes. Observing the output handle alone cannot establish this lifecycle. [Spatializer.cpp](https://android.googlesource.com/platform/frameworks/av/+/refs/tags/android-16.0.0_r1/services/audiopolicy/service/Spatializer.cpp) · [Effects.cpp](https://android.googlesource.com/platform/frameworks/av/+/refs/tags/android-16.0.0_r1/services/audioflinger/Effects.cpp)

## Speaker PCM and tuning

The effect accepts 48 kHz interleaved float PCM with positional input mask `0x3`, `0x3f`, `0x63f` or `0x2d63f`, stereo float output and exactly `AUDIO_DEVICE_OUT_SPEAKER`. Its advertised mode is TRANSAURAL, with levels NONE and MULTICHANNEL. Head tracking, objects, headphones and distinct virtual speaker positions have no verified implementation here. Routing also requires the platform to open a matching spatializer output and select this implementation.

The sheng tuning key in `aeli.h` carries four little-endian 32-bit fields in order. An integration with confirmed values can encode the 16-byte payload as follows.

```java
byte[] tuning = ByteBuffer.allocate(16).order(ByteOrder.LITTLE_ENDIAN)
        .putInt(cap).putInt(index).putFloat(db).putInt(bank).array();
spatializer.setEffectParameter(0x53485001, tuning);
```

AudioFlinger sends `SPATIALIZER_PARAM_INPUT_CHANNEL_MASK` as a 4-byte key followed by `vsize/4` native uint32 masks with no count prefix. `PlaybackThread` supplies the output stage with metadata from spatialized sessions. Android describes stereo as FL/FR packed in the first two lanes of the default 5.1 mixer with four silent lanes. The donor c17 reducer counts positional bits in `0x33ffffff`, uses the low byte for ACN, counts low 30 bits for index masks and assigns zero to the reserved representation. The largest count across the vector gives R. The renderer consumes `min(mixer width, R)` channels, with the original mixer stride. A 5.1 mixer with stereo alone uses 2, stereo + 5.1 uses 6, and adding 7.1.4 still uses 6. This reproduces the c17 reduction on the metadata sheng receives. Equivalence between that filtered set and the donor thread's entire track collection requires a live trace. See `../controls/README.md` for the producer evidence.

Use `cap=0` in the vendor tuple to follow the standard metadata. A nonzero legacy cap asserts R. Processing requires fresh nonempty metadata, a supported effective cap (2, 4, 6, 8 or 12), explicit tuning, sole speaker route, ENABLE and MULTICHANNEL level. A track change that changes the effective cap reopens the PCM stream. Repeated equivalent metadata preserves history. Empty, malformed and zero-width vectors stop processing. AudioFlinger omits empty vectors, so LEVEL NONE and DISABLE also expire the track maximum. A fresh valid vector can resume processing once the other conditions hold. Returning from a non-speaker route needs fresh tuning and metadata. Under NONE then DISABLE an existing stream may drain its 480-frame tail.

The stationary tuning cases covered here use bank 1, index 8 at -9 dB, plus the 7.1 mixer with effective cap 6 at index 0/-18 dB and index 16/0 dB. The remaining controls require explicit producer evidence.

## Local build and replay

Run `bash verify.sh ../out.mapping.of5uGlto` from this directory with the verified donor PCM fixture. The script uses an isolated `out.*`, the sheng Android compiler, bionic headers and existing CRT. It builds the DSO from `effect.c`, `../pcm_stream.c` and `../speaker.c`. `replay.c` loads it through `dlopen` and exercises the AELI entry points against the existing donor comparison files. The comparison aligns the 480-frame delay and includes the drained tail. Artifacts and the exact tool commands remain in the output directory.

The DSO links against the pinned `liboplus_audiox.so`, which loads `libMNN.so`. The renderer reads `SPK_MOVIE_lvl*.bin` and `SPAT_AUDIOX_ROOMMODEL_MUSIC_SPK.bin` under `/odm/etc/spatializer`. The local link sets `DF_1_NODELETE` to keep donor libraries mapped until process exit while releasing per-instance state. The QEMU linker fixture cannot verify the installed effect service's linker namespace or scheduling deadlines.
