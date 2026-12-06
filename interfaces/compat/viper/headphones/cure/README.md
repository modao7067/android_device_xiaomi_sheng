# Cure 耳机交叉馈送的完整驱动回放

此目录验证 sheng 固定的 `AndroidAudioMods/ViPERFX_RE` 提交 `eb65772bb01ef9040f8be034bd9315460f31394c`。Cure 将低通后的对侧声道混入同侧，再经高、低通滤波。适用于立体声耳机的左右耳交叉馈送。上游驱动自身不根据物理设备过滤该参数；在 sheng 接入时仍需由调用者确认媒体走耳机。现有外放包装只暴露扬声器校正。

## 协议与参考

- `driver/src/ViPER4Android.h` 定义 `65581`（Cure 开关，0/1）和 `65582`（强度，0/1/2）。完整 AELI 收到 `EFFECT_CMD_SET_PARAM` 的 20 字节小端数据，五个 32 位字依次为 status=0、psize=4、vsize=4、ID、值。`ViperContext` 解析后，`ViPER::DispatchCommand` 选择 `Cure::SetEnable` 或 `SetPreset`。强度 0 也启用独立的一组系数。
- `driver/src/viper/ViPER.cpp` 中三个预设的 `(cutoff, feedback)` 分别为 `(650,95)`、`(700,60)`、`(700,45)`。`Crossfeed::Reset` 对无符号整数 feedback 就地除十，实际用于系数计算的值依次为 9、6、4。`Cure::Process` 串接 `Crossfeed` 和 `PassFilter`，后者在 48 kHz 下使用 10 Hz 高通与三级 18 kHz 低通。
- `verify.py` 按上述方程独立计算 PCM，另计完整驱动公共 limiter 的 255 帧延迟和低于阈值时的增益包络。参考计算使用双精度滤波，比较界限为归一化 float 的最大绝对误差 `2e-6`。原有完整驱动的 19,200 帧关闭基线另作逐字节校验。这里的开启参考来自固定上游的系数与传递函数，尚无独立闭源原版的开启录音对照。

## 复跑

```bash
bash replay.sh /mnt/e/XiaomiPad6SProPort6.18-artifacts/reports
```

脚本编译 ARM64/Bionic 小客户端，在新的 `out.*` 内写入输入、完整输出、计算参考、命令日志和 `receipt.json`。驱动来自只读的 `viper-sheng-legacy-20261206/arm64-bionic/libv4a_re.so`，SHA-256 为 `4cdb31b4fb2b603e7110b6db383fc0e6a160cf5046e46dd07c0989e076954992`。输入和关闭基线也核对固定 SHA。QEMU 通过 AELI 创建实例，回读 48 kHz、立体声、float、每块 1,920 帧的配置。主 effect 开启前和关闭后均核对 `-ENODATA` 与输出哨兵；Cure 开关在已启用的同一实例内发送。输出使用独立缓冲区，未经系统混音、编码或蓝牙传输。

前十块用归档音频。后续每个预设各经历两次开启和关闭，重开时只发送开关。每段含分离的左、右脉冲、不同频率的双声道信号和末帧脉冲。与同时间轴持续关闭的对照逐位比较，并与独立新建实例的各预设响应核对。切换后的首 255 帧仍有前一状态的在途样本，自第 255 帧（从 0 计）起关闭恢复基线，重开恢复对应预设。整段再冷启动复跑并比较全部字节。已核对的收据在 `verified.json`。

## 与五档环绕的关系

VHE 的开关、强度为 `65544/65545`，使用独立的处理链。固定上游 `PConvSingle::ProcessKernel` 两个重载均返回 0，`VHE::Process` 在卷积实例不可用时保留原缓冲。既有归档 `viper-sheng-headphone-surround-20261206/report.txt` 记录三种输入的五档均与关闭逐字节一致。Cure 三档交叉馈送用于单独的耳机效果；VHE 五档仍未实现。
