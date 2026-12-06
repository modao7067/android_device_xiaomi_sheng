# ViPERFX_RE for sheng speaker media output

- Upstream: [AndroidAudioMods/ViPERFX_RE](https://github.com/AndroidAudioMods/ViPERFX_RE)
- Pinned revision: `eb65772bb01ef9040f8be034bd9315460f31394c`
- Upstream authors credited by its README: ViPER520 and Zhuhang; reverse engineering by Martmists and Iscle.
- The upstream `module/LICENSE` applies to the Magisk module template. The upstream checkout has no top-level license file. The sheng AudioEffect ABI adapter is Apache-2.0.
- Adapter accepts the built-in 48 kHz stereo media mix and PCM float/16-bit paths, caps callback blocks at 4096 frames, and only exposes speaker correction parameter 65603 to the Settings controller.
- Product module: `libsheng_viper_re`; AudioEffect UUID: `90380da3-8536-4744-a6a3-5731970e640f`.

Before building, run `git submodule update --init interfaces/compat/viper/driver` at the device-tree root to obtain the pinned upstream source. Offline and device replay receipts are stored outside the source tree in the workspace report directory.
