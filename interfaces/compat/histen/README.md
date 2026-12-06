# Huawei Histen 扬声器音乐处理

sheng 使用华为原厂 Histen integration 和 core，按扬声器 `SCENE_MUSIC` 的调用顺序创建实例、初始化、启用、发送 96 字节参数并处理音频。输入和输出均为 48 kHz 双声道交错 float32，每块 240 帧。`stock.sha256` 固定加载器、原厂库、配置和场景参数的身份。

## PCM 接口

`histen_replay.c` 通过原厂 AELI 接口管理实例。`config_file_compat.c` 将原厂请求的九个 SWS 配置映射到处理组件的工作目录。`render --stream` 在一个进程中保持连续音流的状态，标准输入接收 PCM，标准输出返回等长 PCM，诊断信息写到标准错误。每满一块立即返回结果。到达 EOF 时会补齐最后一块，输出裁回实际输入的完整立体声帧数。残缺的立体声帧返回 41。需要保留算法尾音时，在关闭输入前显式送入静音。

## 构建和独立回放

`package.sh` 从已核验的原厂提取目录创建可独立运行的组件。源目录包含 `ld-musl-aarch64.so.1`、`lib/`、`etc/audio/sws/` 和 `payload.bin`。在安装有 AArch64 Linux GCC 的主机执行：

```sh
sh /path/to/histen/package.sh /path/to/verified-stock-bundle /path/to/new-package
```

在包目录执行 `sha256sum -c SHA256SUMS`，然后在兼容的 Android 设备上运行：

```sh
sh /path/to/package/histen-pcm < music.f32 > processed.f32
```

主程序使用包内原厂 musl 解释器。无参数的 `render` 保留文件回归入口。`drop_privileges.c` 供独立诊断使用。
