# sheng 蝰蛇耳机交叉馈送（Cure）

`libsheng_viper_cure` 为独立 ODM `soundfx` 模块，使用产品 `hardware/audio_effect.h` 的 AELI 3.0 insert 接口。实现 UUID 为 `1cb8702a-68e8-4e11-9f0a-5d0c08f9a5b7`，描述符名称为 `ViPER Cure headphone crossfeed`。模块复用固定上游的 Cure、Crossfeed、PassFilter 及双声道 SoftwareLimiter。协议与参考 PCM 来源见 `cure/README.md`。VHE 五档卷积环绕仍未实现。

## 调用

以实现 UUID 创建实例；发送 `INIT` 和 `SET_CONFIG`，配置 48000 Hz、FL/FR、交错 PCM float、输入 READ，输出 WRITE 或 ACCUMULATE。处理时显式提供输入输出 buffer，单次 1–4096 帧，二者帧数相同。调用 `SET_DEVICE` 告知当前单一输出设备；`ENABLE` 打开主 effect。初始 Cure 关闭、强度 2。用 `SET_PARAM` 的 4 字节键、4 字节整数值设置 `65582` 强度 0/1/2、`65581` 开关 0/1，可用 `GET_PARAM` 回读。Cure 关闭时，已启用的耳机驱动采用上游含 255 帧在途样本的公共 limiter 基线。`DISABLE` 或变更设备会清理 DSP 历史；主 effect 禁用时返回 `-ENODATA`，输出保持调用方原值。

路由通知只接受明确的 wired headset、wired headphone、USB headset、Bluetooth A2DP headphones 和 BLE headset 设备类型进行处理。设备未知、外放、通用 A2DP 及 A2DP speaker 会令 `process` 返回 `-ENODATA`。如蓝牙栈只发布通用 A2DP，调用方还需要可靠的耳机身份和单一输出路径；该条件尚待真实路由查证。HAL 7 的单次设备通知本身无法证明没有并行输出。当前阶段仅提供模块和离线测试。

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
