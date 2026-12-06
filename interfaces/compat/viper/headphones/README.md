# sheng 蝰蛇耳机交叉馈送（Cure）

`libsheng_viper_cure` 为独立 ODM `soundfx` 模块，使用产品 `hardware/audio_effect.h` 的 AELI 3.0 insert 接口。实现 UUID 为 `1cb8702a-68e8-4e11-9f0a-5d0c08f9a5b7`，描述符名称为 `ViPER Cure headphone crossfeed`。模块复用固定上游的 Cure、Crossfeed、PassFilter 及双声道 SoftwareLimiter。协议与参考 PCM 来源见 `cure/README.md`。VHE 五档卷积环绕仍未实现。

## 调用

以实现 UUID 创建实例；发送 `INIT` 和 `SET_CONFIG`，配置 48000 Hz、FL/FR、交错 PCM float、输入 READ，输出 WRITE 或 ACCUMULATE。处理时显式提供输入输出 buffer，单次 1–4096 帧，二者帧数相同。框架通过 `SET_DEVICE` 告知输出设备类型；`ENABLE` 打开主 effect。初始 Cure 关闭、强度 2。用 `SET_PARAM` 的 4 字节键、4 字节整数值设置 `65582` 强度 0/1/2、`65581` 开关 0/1，可用 `GET_PARAM` 回读。Cure 关闭时，已启用的耳机驱动采用上游含 255 帧在途样本的公共 limiter 基线。`DISABLE` 或变更设备会清理 DSP 历史；主 effect 禁用时返回 `-ENODATA`，输出保持调用方原值。

明确耳机输出类型支持 wired headset/headphone、USB headset、A2DP headphones、BLE headset。普通 A2DP 由下面的端点协议授权。扬声器、A2DP speaker、SCO、混合掩码以及未授权的普通 A2DP 均返回 `-ENODATA`，保持输出 buffer 原值。

## 普通 A2DP 的 Java 合约

产品平台控制器以实现 UUID 创建 `AudioEffect`，持有该实例的控制权，监测媒体策略路由。键和值均使用 `ByteBuffer.order(ByteOrder.nativeOrder())` 编码，每个整数占 4 字节。Java 只发送参数，框架向 effect 发送 `SET_DEVICE`。

| 操作 | 键 | 值或返回 |
| --- | --- | --- |
| 读实例的路由代号 | `0x53484302` | `getParameter(byte[] key, byte[4] value)` 必须返回 4；值为 0 时无可授权的普通 A2DP 路由。原样保留全部 32 位。 |
| 核验或续期 | `0x53484301` | `setParameter(byte[] key, byte[32] value)` 成功返回 0。按顺序写 `[1, generation, outputCount, internalType, category, deviceClass, addressHi24, addressLo24]`。 |
| 撤销 | `0x53484301` | `setParameter(key, 0)`，值长 4 字节。可在任意路由撤销。 |
| 交叉馈送 | `65581` / `65582` | 分别为开关 `0/1` 和强度 `0/1/2`，支持回读。`setEnabled()` 控制整个 insert。 |

1. 先读代号，再用媒体 `AudioAttributes` 调 `AudioManager.getDevicesForAttributes()`。要求恰好一个输出，`getInternalType()==0x80`，有完整蓝牙地址。用该地址查询 `getBluetoothAudioDeviceCategory()` 和对应 `BluetoothDevice.getBluetoothClass().getDeviceClass()`；CoD 不可用编码为 0。分类取自耳机 `HEADPHONES=3` 时接受 CoD 0、`0x0404` 或 `0x0418`。分类 `UNKNOWN=0` 时只接受可穿戴耳机 `0x0404` 或头戴耳机 `0x0418`。其他分类及矛盾的证据均拒绝。
2. 再读一次媒体输出，核对唯一设备、内部类型和完整地址。将如 `12:34:56:78:9A:BC` 拆为 `0x123456, 0x789abc`（示例地址）。拒绝脱敏、占位及无效地址。一次提交完整 32 字节；成功后写强度、交叉馈送开关并 `setEnabled(true)`。
3. 每秒重新取当前代号和真实路由、类别，使用同一实例续期。成功的同地址续期保留 DSP 历史。3 秒单调时钟租期届满后，下次处理、读代号或提交证明时清理授权及历史。端点、类别或输出集变化时先撤销，关闭或释放实例，再为新端点重新核验。控制权丢失时释放实例。在路由监听缺失、权限异常、回读或写入失败时停止启用。
4. 同类型 `SET_DEVICE(0x80)` 也使旧代号失效；`INIT`、`RESET`、`DISABLE`、普通 A2DP 重新配置同样失效。Java 应串行处理路由、重连、暂停和续期，丢弃旧异步结果。需要纯干声时关闭主 effect；只关 `65581` 会保留上游 limiter。

HIDL 7 的 `SET_DEVICE` 给 AELI 的数据只有内部设备类型。native 核验可信控制器给出的端点证据，不能独立读出正在播放的蓝牙地址。若两个 `0x80` 端点间的切换未触发 HAL 通知，撤销取决于控制器的事件或重新查询；通知前已开始的音频块可能沿用旧授权。回放覆盖上述协议以及续期期间的 PCM 连续性。

## 主机复跑

在 Android 源码根运行，第一条命令输出独立的固定上游参考目录，将该绝对路径作为第二条命令的最后一个参数。

```bash
v=device/xiaomi/sheng/interfaces/compat/viper/headphones
bash "$v/cure/replay.sh" /mnt/e/XiaomiPad6SProPort6.18-artifacts/reports
python3 -B "$v/product_replay.py" \
    out-sheng-viper-only-20261206/validated-module.0qIMNZ \
    /tmp/sheng-viper-readback.936QJ5 "$reference"
```

首个参数为已核验 speaker 产品定向构建的 `commands.json` 和 `platform-command.json` 所在目录，第二个参数可替换为具有相同产品 `system/bin/linker64` 和 `system/lib64` 的运行根。脚本从耳机模块的 `Android.bp` 读取源文件、头文件目录和优化参数，复用 sheng ODM 的 Clang、CRT、platform libc++ 和链接参数，创建独立 `out.*`。`commands.json`、ELF 信息、产品模块、两条控制序列的原始 PCM 和 `receipt.json` 均在该目录。测试客户端在加载库前降权。它还验证描述符、参数回读、无效输入、切换路由时的清理、原位处理及累加写入。此定向构建独立于整机 Soong 图与框架注册。
