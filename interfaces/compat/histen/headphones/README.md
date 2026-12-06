# Histen 蓝牙耳机音乐后端

`hvs-worker` 在独立 AArch64 进程内调用原厂 OHOS AELI integration 和 `libhvs.so`。每条音流创建一个实例，按 INIT、ENABLE、SET_PARAM 顺序设置 `40314 HVS_HEADPHONE_MUSIC`。96 字节参数使用供体 probe 的设备类别 3、场景 1、固定头位。`a2dp-headphones-music` 开启空间处理，`stock-off` 让供体处理同一输入并关闭空间处理。

## 构建和回放

在本目录用 AArch64 Linux GCC 和空的 WSL 原生输出目录构建。`inputs.tsv` 列出每一项供体文件的 SHA-256、包内路径、来源和原厂分区路径。构建从本目录及 sheng 已有的私有 OHOS 运行库复制并验证这些文件。`assets.c` 在 worker 进程内将原厂读取的三个 vendor 文件名映射到包内 `etc/audio`，XML 仍交给原厂 libxml2 解析。

```sh
src=$PWD
work=$(mktemp -d)
OUT_DIR="$work/bundle" "$src/build.sh"
(cd "$work/bundle" && qemu-aarch64 -E LD_LIBRARY_PATH=./lib ./hvs-worker a2dp-headphones-music) < input.f32 > wet.f32
```

标准输入和输出均为 48 kHz 双声道交错 float32 LE。每满 240 帧返回一个处理块，持续保留原厂内部 256 帧运算块的状态。EOF 时补零并裁回完整立体声帧，残缺一个立体声帧即报错。需要尾音时由调用方显式送入静音。诊断写入 stderr。整套包以只读方式部署，工作目录设为包根目录，`LD_LIBRARY_PATH=./lib` 仅传给该进程。

从新的空目录重建并与保存在 E 盘的开、关两组供体 PCM 比较：

```sh
work=$(mktemp -d)
DONOR_EVIDENCE=/mnt/e/XiaomiPad6SProPort6.18-artifacts/reports/histen-headphone-donor-20261206-01/evidence \
  OUT_DIR="$work/bundle" RESULT_DIR="$work/results" ./replay.sh
```

## 接入 sheng 所需条件

供体在默认音乐场景将 A2DP 和 NearLink 送入 `EFFECTCHAIN_BT_MUSIC` 的 `hvs`。本后端只固定实现头戴音乐参数。调用方须确认当前活动路由为 A2DP 耳机、适用该预设且上游能提供上述 PCM。只有 A2DP 类型、缺少端点分类时应保持原路由。通话、蓝牙音箱、有线、USB 和 LE Audio 的标定需各自提供证据。动态头部跟踪和耳机型号自动识别仍需系统侧输入。

### Android insert 接入建议

1. 产品侧选入 `libsheng_histen_headphone_effect` 和 `sheng-histen-hpd`。前者安装到 `/odm/lib64/soundfx`，后者携带 init rc、HVS worker、原厂素材及已有私有运行时。确认产品使用的 64 位 legacy effects factory 搜索该目录。在对应 `audio_effects.xml` 的 `libraries` 和 `effects` 中分别加入以下元素。只注册，在已确认的音乐会话按需创建实例。

```xml
<library name="sheng_histen_headphones" path="libsheng_histen_headphone_effect.so"/>
<effect name="sheng_histen_headphone_music" library="sheng_histen_headphones" uuid="7aa3b182-1e54-5c1c-b614-c42db46e3aa8"/>
```

2. 按实现 UUID 创建，type UUID 为 `401142ee-2738-5125-a076-02e13480331a`。桥协商 48 kHz、双声道交错 float32，支持 WRITE 和 ACCUMULATE，聚合为每包 240 帧。exact `AUDIO_DEVICE_OUT_BLUETOOTH_A2DP_HEADPHONES` 可直接启用。generic A2DP 默认直通，控制器在核实当前活动端点适用头戴音乐预设后，发送 `EFFECT_CMD_SET_PARAM`，key `0x53485048`、value `1`，均为本机序 uint32。value `0` 撤销。每次 `SET_DEVICE` 重新判定，同类型换耳机也应通知。多设备同时输出或无法取得可靠路由通知时由控制器停用实例。单个 mask 无法标识物理端点。切勿全局挂到所有音乐输出。

3. init 以 `nobody` 启动 `/vendor/bin/sheng-histen-hpd`，创建 `/dev/socket/sheng_histen_hp`（`0600 audioserver audio`）。`hal_audio_default` 连接后，服务在 `/vendor/bin/sheng-histen/` 下通过 `sheng-histen-hp-launcher` 进入 `sheng_histen_hp_worker` 域。启动器设置 `NO_NEW_PRIVS` 和资源限制，执行 `./hvs-worker --insert`，私有库路径为 `./lib`。每条连接使用独立的原厂实例，最多四条；40314 配置成功后 worker 发送就绪标记。

4. `GET_PARAM(0)` 返回 int32 就绪状态，`GET_PARAM(1)` 返回已交付且高于约 −100 dBFS 的湿声块计数（低、高两个 uint32）。就绪标志只表示冷启动成功。socket 收发在独立线程，回调按序号取已完成块。240 帧回调预留 4 块即 20 ms，960 帧预留 8 块即 40 ms，另计 HVS 与蓝牙链路延迟。服务缺失或处理迟到时使用原 PCM，湿声与直通之间在块边界渐变。部署验收应检查 offload 路径确实提供可插入的 PCM、非静音音乐下的湿声计数增长、实际回调期限和换路由后的直通。

### WSL 独立端到端回放

在有 mount namespace 权限的 WSL 环境运行。`HISTEN_ANDROID_SYSTEM` 提供测试 linker 和 Bionic 库，可用 `ANDROID_BUILD_TOP`、`HISTEN_CRTBEGIN` 指定构建树和 CRT。脚本对照开关两组完整供体 PCM，使用实际 Android ELF 服务及打包的 HVS worker 检查 effect 输出。QEMU 的 exec 转发脚本只在测试根中生成。输入仍为 48 kHz，默认按四倍墙钟时间喂入样本以检查数字输出。设 `HVS_TEST_PACE=1` 可单独试验 5 ms 周期。每次使用新的 `OUT_DIR`。

```sh
OUT_DIR=$(mktemp -d) \
HISTEN_ANDROID_SYSTEM=/mnt/e/XiaomiPad6SProPort6.18-artifacts/reports/oppo-audio-offline-20261206-101657/qemu-root/system \
DONOR_EVIDENCE=/mnt/e/XiaomiPad6SProPort6.18-artifacts/reports/histen-headphone-donor-20261206-01/evidence \
./verify_insert.sh
```

成功时输出 `insert-results.json`，保存两种回调周期的逐块对照数和回调计时。原采样率下的 ARM 实时余量、实际蓝牙链路和声学延迟需在目标系统测量。
