# 原厂 Speaker/Music 输入映射

在本次固定版本的 OPPO donor 中，Android 输入是交错 float，`oplus_algo_spat_process` 的实参是按 Android 声道位顺序排列的 S32 平面。每块 480 帧，每个平面连续占 480 个样本。对于测试的精确小幅值，核心入口每个样本等于输入 float 乘以 −2³¹。验证覆盖静音、逐个声道的正负双脉冲与有符号序列，也覆盖所有声道同时输入。此次入口采样只覆盖上述幅度；后续最终 stereo 回放另含满幅、过幅、接近零和非整数定点值。

| Android 输入 | 本次测得的平面顺序 | 请求上限 4 时会改变输出的声道 | 按输入宽度设上限时 |
|---|---|---|---|
| `0x3` stereo | FL FR | FL FR（实参为 2） | 两路均改变输出 |
| `0x3f` 5.1 back | FL FR FC LFE BL BR | FL FR FC LFE | 六路均改变输出 |
| `0x63f` 7.1 | FL FR FC LFE BL BR SL SR | FL FR FC LFE | 八路均改变输出 |
| `0x2d63f` 7.1.4 | FL FR FC LFE BL BR SL SR TFL TFR TBL TBR | FL FR FC LFE | 十二路均改变输出 |

上限为 4 时，后续声道的样本仍在原始缓冲的后续平面中。在前四平面未观测到其贡献，单独激励它们的最终 float stereo PCM 与独立静音会话相同。以上是核心入口和末端的测量，无法由此推出核心内部滤波矩阵、混响尾长或所有其他模式的行为。位序缩写采用 Android positional mask，FC 为前中置，LFE 为低频效果声道。

## 调用和对照

`probe.cpp` 使用 donor 构造函数和生成的 Android AudioConfig 配置 48 kHz、float、480 帧、立体声输出，每个激励单独建会话。调用原厂 `setParam` 设置 `0x100100b9=1`（speaker support）和 `0x100100ba`（本测试选择的通道上限），再 `setDevice(2)`、选择 MULTICHANNEL level 并 enable。两个参数在该 ELF 的 `setParam` 分支可分别追到 `0x10ba24`、`0x10b84c`。运行日志同时核对实际 `dev_id=0`、服务类型 0，以及每块 AIDL 消费、产出数和真实核心返回值。

数据经过原厂 `processforAidl`、`process`、格式转换、AudioX 核心与立体声返回。测试在核心符号处先保存入参，再原样转发同一个 handle、样本和控制参数给 `liboplus_audiox.so`。Linux memfd 仅承载 QEMU 中的 FMQ 内存。本次没有 Binder 客户端、AudioFlinger 或物理播放。完整资产从 donor ODM 在私有 mount namespace 只读提取，回放目录记录各资产哈希。

原有块对照给两边送相同的原始 S32 缓冲，只能验证直接核心调用的兼容性。新的 `speaker_pcm.h` 实现上述平面布局，并依照原厂入口使用静止姿态（首分量为 1，其余为 0）。旧接口仍保留原姿态。逐项比较两条完整路径时曾在立体声第二块的输出样本 480 出现首个差异。对照两侧核心输入和控制参数后定位到姿态首分量；纠正后完整入口回归逐位通过。诊断运行可查 `../out.mapping.UFwPraP5`。

## 最终 stereo 对照范围

`compare_pcm.cpp` 通过 donor 的构造函数、原厂参数与设备接口建立独立会话，直接调用 `processforAidl`。此测试不拦截 PCM 符号。每块核对原厂实际消费和产出数，然后比较 960 个 float 的位表示。激励覆盖单声道、同时激励、满幅及过幅、近零和静音尾块。同址与分址交替；在正常块前插入错误输入长度、输出容量和 NaN 后，再核对有效块及尾块。拒绝输入时输出哨兵也须保持原值。

四种输入 mask 各自遍历五种上限，固定 bank 1、index 8、−9 dB。7.1、上限 6 另测 index 0 / −18 dB 和 index 16 / 0 dB。输入 `0`、`0x33`、`0x603`、`0x60f` 及四声道输出在 donor 的 `isSupportedChannelMask` 与候选 open 处核对拒绝。上限 0 的拒绝是适配器自己的输入规则。

提供 sheng 真机 `AudioSystem` 的 speaker MUSIC 曲线收据时，`pcm` 模式再对 7.1、上限 6 运行两种 bank × 17 个 OEM index × 收据内 26 个 nominal dB。每个组合新建会话，通过 donor `setParam` 输入 folding=1、rotation=1 或 0，分别选择 bank 0 或 1。经 `setParamforSpeaker` 输入 index 与 float dB。核对 donor 的 rotation 日志、按组加载的五个参数文件、实际 speaker/music 核心实例的加载 level 和处理 dB，最后核对整个输出。两个 bank 的对应文件 SHA-256 逐对相同，因此识别 bank 需用原厂控制与文件日志。每个会话的 SHA-256 和块数见 `pcm-results.json`。曲线档位 `policy_step` 和 OEM `index` 独立记录。

原厂 level 1、2、3、4、5 依次对应 index 0–3、4–7、8–11、12–14、15–16。两个 bank 各有五个 level。`controls/` 中的静态取证说明原厂生产端如何选上限、发送 index、由端口增益计算 dB 及由旋转和折叠状态选择 bank。对 sheng 当前 1/25 档，AudioSystem 给出 nominal −55.157894 dB；发送给 donor 的实际端口 dB 仍需播放时取证。26 档曲线只用于构造回放输入。这里覆盖静止扬声器音乐的新建会话，未测活动会话内的切换、物理单元分配或播放时延。

## 离线复跑

以实际曲线运行完整 stereo 对照（省略曲线路径时仅运行原有布局回归）：

```bash
bash replay.sh /mnt/e/XiaomiPad6SProPort6.18-artifacts/reports pcm \
    "$WORKSPACE/reports/oppo-spatial-pcm-20261207-0046/volume-curve.log" --jobs 6
```

逐声道 S32 映射可从本目录运行 `bash replay.sh /mnt/e/XiaomiPad6SProPort6.18-artifacts/reports`。每次在上级目录创建新的 `out.mapping.*`。`mapping.json` 给出逐声道非零平面、最终 stereo 与静音对照的数值最大差和 PCM SHA-256；每个布局和上限子目录包含原始 `.bin` 与 `.log`。`.bin` 每块依次为输入宽度 × 480 的小端 S32 和 960 个小端 float 输出。

两次带时间标记的完整回放分别位于 `../out.mapping.wc16XoLw`、`../out.mapping.kQmDIZts`。每次 8 组设置、72 个独立会话、288 块，逐样本验证 1,167,360 个核心输入值，两轮所有激励的输出 SHA 一致。最终目录的 `repeat.json` 记录两轮核对身份。

初次运行缺 Android ashmem，构造 FMQ 失败（`out.mapping.U57HqjlV`）。改用 memfd 后，仅提供 speaker 资产导致默认耳机配置加载报错（`out.mapping.Us3aIToG`）；改从 ODM 提取完整 spatializer 资产。随后未设置通道上限的会话报告 `mMaxChannelCount 0`，探针主动中止（`out.mapping.mAqyZW7v`）。试跑中日志混入 stdout 使二进制长度校验失败（`out.mapping.B8csCr9z`）；最终使用单独的捕获文件。失败或旁路结果均未计入映射。
