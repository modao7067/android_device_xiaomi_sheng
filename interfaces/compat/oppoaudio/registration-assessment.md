# 播放效果注册可行性评估

## 已完成的设备树适配

普通 OReality/AudioX stereo 算法已封装为私有静态模块 `libsheng_oppo_oreality_core`。数据身份由 `inputs.tsv` 固定，新增的 `oreality` profile 只提取并校验普通 AudioX 的 HP_MUSIC 数据，原有 Spatializer profile 保持默认且单独校验。`verify-oreality.sh` 使用 sheng AArch64 Clang、Bionic 头文件、现有 R2 CRT 和 ODM 运行库，在 QEMU 中回放固定的 40 个 480 帧 interleaved S32LE stereo 块。

对比结果保存在验证 OUT_DIR 的 `comparison.json`：输出长度 153,600 字节，SHA-256 与 `stereo/music-mix.pcm` 相同，逐字节相等。输入转换为核心要求的左右平面缓冲，再按交错播放器格式输出。既有 `verify.sh` 也已回归运行通过，包括原 Spatializer 算法的 PCM 和六个输入声道差分。

## 注册判断

当前目标 ROM 的 `VENDOR/etc/vintf/manifest.xml` 声明 Android HIDL Effects Factory @7.0。OPPO `libOplusAudioxAidl.so` 是 AIDL effect factory 插件，导出 AIDL 的 `queryEffect/createEffect` 工厂入口；它不是 HIDL @7.0 实现，也没有传统 HIDL effect library 的 `AELI` 描述符。因此直接将原厂 AIDL 插件加入 sheng 的效果配置不能注册为可播放 HIDL 效果。

算法本身可作为播放器/HAL 效果适配器的后端。若继续做系统播放注册，需要另写一个 HIDL @7.0 可调用的 effect shim（或在既有 HIDL factory 兼容层中桥接），将配置、流格式、启停/重置及 buffer provider 生命周期映射到本模块；还需经过设备专属 effect 配置注册、安装路径和 SELinux 检查。产品配置位于本目录之外，本次变更范围禁止修改，因此未接入设备效果注册或报告已在播放器生效。也未构建该 shim，未进行实机播放验证。

## 后续可验证门槛

- 在授权的设备专属产品集成层增加单一安装路径注册，并保留 ROM 当前 HIDL factory 身份。
- 构建并检查实际生成的 effect 插件 ABI、依赖和 SELinux 标签；确认不会与 Dolby、MiSound 或场景选择器产生并发/优先级冲突。
- 通过真实 factory 枚举与 effect create/process/release 验证，再进行固定 PCM 和实机 A/B 回放。
