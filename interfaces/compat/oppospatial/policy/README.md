# sheng 扬声器空间音频输出策略

`speaker-profile.patch` 以设备树为补丁根。仅从 sheng 原厂 ODM 提取一个 mixPort，并在已有 `Speaker` 路由末尾追加该 source。保留现有主输出、deep buffer、耳机、蓝牙、USB、效果注册和功放配置。当前设备树已接入该策略。`verify.py` 逆向应用补丁核对父版，解析父版及候选的全部 XInclude，以本树 HIDL 7.1 schema 校验完整配置，并核对两个效果 ELF 的身份与导出。WSL 离线入口如下。

```sh
cd /root/sheng-pixelos/android/device/xiaomi/sheng
git apply --reverse --check interfaces/compat/oppospatial/policy/speaker-profile.patch
python3 -B interfaces/compat/oppospatial/policy/verify.py
```

## 本机策略来源

* Windows 项目 `reports/oppo-spatial-route-20261207-004040/policy.txt` 第 38 行记录实际加载 `/vendor/etc/audio/sku_kalama/audio_policy_configuration.xml`。第 1792 行记录 spatializer 不支持。`audio.txt` 第 775–789 行中输出 handle 为 0，binaural/transaural 均为 false。`registry.txt` 记录运行的 core `IDevicesFactory@7.1` 与 `IEffectsFactory@7.0`。
* Android 根下 `vendor/xiaomi/sheng/proprietary/odm/etc/audio/sku_kalama_qssi/audio_policy_configuration.xml` 第 127、438–443 行包含 `spatial output`、独立 `AUDIO_OUTPUT_FLAG_SPATIALIZER`、PCM16/48000/stereo，以及 `Speaker`、有线耳机路由。该原厂文件也为若干蓝牙/USB 端口提供空间化。候选只取内置外放。`hardware/qcom-caf/sm8550/audio/primary-hal/configs/kalama/audio_policy_configuration.xml` 有同一格式，但其 spatial 路由表不含 `Speaker`；本候选的外放依据是 sheng 自己的 ODM。
* 当前 SKU 父版 SHA-256 `8f800c4a8de3e34203197e8e4d93bcdfa01e6350e9ff83e4aebc77f5677eab72`，与 R2 产品输出一致。ODM SHA-256 `a062d1fabcd89a83f08aa69a9e0c3ea434a52ff233c0bad61abbf23f09f5d820`。候选 SHA-256 `ec4c84230e286ae5e14f5596083d6c21e6ab3b22353f137c174254cb0ade453e`。去除新增 mixPort 和 `Speaker` 新增 source 后，逐字节恢复父版。

## Android 17 到 PAL

1. `frameworks/av/services/audiopolicy/service/AudioPolicyService.cpp:323` 先对 MEDIA 做能力查询，再创建引擎。`managerdefault/AudioPolicyManager.cpp:1319` 要求 profile flags **恰等于** SPATIALIZER，并检查可路由设备；`getSpatializerOutput` 复用或打开匹配输出。`AudioOutputDescriptor.cpp:812` 在没有显式 mixer config 时给混音器 5.1。多声道输入和双声道 HAL sink 可同时成立。将 XML sink 写成 6 声道不能证明六个物理功放的工作状态。
2. 标志值 `0x40000` 在 `system/media/audio/include/system/audio-hal-enums.h`；7.1 XSD 接受它且允许文档版本 `7.0`。`Serializer.cpp:491` 兼容精确的 `FAST|DEEP_BUFFER` 历史组合。`frameworks/av/media/libaudiohal/impl/DeviceHalHidl.cpp:289` 仅在非 7.1 分支把 SPATIALIZER 降为该组合；本机 7.1 路径经 `openOutputStream_7_1` 传原标志。`AudioFlinger.cpp:3064` 在 HAL 开流成功后才创建 `SpatializerThread`。`Threads.cpp:8196` 检查输出级 spatializer，缺失时还可能创建最终 downmixer，因此仅见该线程不足以证明 OPPO 已处理 PCM。
3. `hardware/qcom-caf/sm8550/audio/primary-hal/hal/AudioStream.cpp:1909` 将 flag 映射到 `PAL_STREAM_SPATIAL_AUDIO`。R2 的 `vendor/lib64/hw/audio.primary.kalama.so`（SHA-256 `4a07c2a3a56c002145bcf04dff8485efd39423e5e605bedb47f073281402db5d`）在 `GetPalStreamType` 的 `0x35b5c` 检查 bit 18，`0x35b7c` 返回 27，与 `pal/inc/PalDefs.h:382` 对应。原厂 `odm/etc/usecaseKvManager.xml:119` 给出 RX 图键 `0xA1000000 → 0xA1000018`，第 823 行起的 speaker DevicePP 包含该 stream type。静态证据到此为止，实际 DSP 开流和六路功放需要运行时证据。

## 实际库与独立选择的缺项

* sheng 现有 `libswspatializer.so` 与 R2 产物 SHA-256 同为 `6252a830c7b01963a8a54281a6908d342e36bf7a012e7aa5d76f3c2488771846`。ELF 导出 legacy `AELI`。`DlbEffect::kDescriptor`（本 ELF 地址 `0x21d74`）的名称为 `DAP_Spatializer`，type 和 impl 均为 `ccd4cf09-a79d-46c2-9aae-06a1698d6c8f`。这是标准 spatializer type，也是当前注册的 Dolby 实现。`installed.txt` 中两份效果 XML 均指向它。能匹配描述符与成功创建、查询能力、处理帧仍是不同验证步骤。
* E 盘 reports 下 `oppo-oreality-20261206-0743/odm-effects.xml:86` 将 OPPO spatializer 实现 `de4d6aaf-4e9d-473d-8168-4ce92d50a637` 指向 `libOplusSpatializerAidl.so`；同文件第 83 行的普通 AudioX 独立注册。真库 SHA-256 `4aa7cd3a7fae520a2bde18d48ab092e4d72a23eec3bb6e419e23278cf9dc0fb7`，有 `queryEffect/createEffect/destroyEffect`，缺少 `AELI`。`frameworks/av/media/libeffects/factory/EffectsXmlConfigLoader.cpp:83` 明确以该符号加载 legacy 库。已有 `interfaces/compat/oppospatial` 使用真实 `liboplus_audiox.so` 与资产，并有 PCM 对照；静态核心本身不能注册到 HIDL 工厂。
* `EffectsFactoryHalHidl.cpp:141` 按 **type** 收集候选，`Spatializer.cpp:265–275` 在 output-stage 先创建 `descriptors[0]`，随后以同一 impl UUID 附着指定输出。mixPort 不携带实现选择。增加第二个同类型注册无法可靠提供两个独立引擎；仅落地本补丁还可能使已有 Dolby spatializer 首次具备策略资格。保留 Dolby 和 OReality 的同时选择 OPPO，需要已验证的设备侧选择/委派机制，以及可在 HIDL 工厂创建的 OPPO 适配实现。`Spatializer.cpp:337–416` 查询头跟踪能力、levels、modes 和输入 masks。内置扬声器在 `SpatializerHelper.java:90` 对应 `TRANSAURAL`。适配层应如实报告已验证能力并接受本机 output-stage 配置。
* 端到端判据为同次会话的活动 Speaker patch、SPATIALIZER 线程、输出级实际 impl UUID、输入 mask/帧及立体声输出，伴随六个物理功放状态；普通 Dolby/OReality 模式以及有线/蓝牙耳机切回后，须用各自实例和输出路由对照。`sheng-six-speaker-20261206-1424/oreality.amps` 的 TLH/TLL/TRL/BLH/BLL/BRL 是原路径快照；同目录 `dolby.amps` 仅有标签，无数值。上述静态检查完成后，临时挂载的同一版 SKU 已在普通 MediaPlayer 的 5.1 AAC 播放中验证。Speaker port 3、输出 IO 77 上的 OPPO 实例累计处理 106560 帧，非零输入和输出回调分别为 222、221。该测试使用固定调音参数，未验证普通双声道媒体及各个扬声器的声学输出。
