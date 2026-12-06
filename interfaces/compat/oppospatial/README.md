# sheng 的 OPPO 扬声器 Spatializer 核心

`libsheng_oppo_spatial_speaker` 是设备专属 AArch64 静态库。最终使用者需链接清单指定的 `liboplus_audiox.so` 并提供经校验的原厂资产目录。每个实例用于一个内置扬声器音乐会话。调用者以空指针接收新实例，串行处理和关闭。

## Android float PCM 固定块入口

`speaker_pcm.h` 提供 `sheng_speaker_pcm_open`、`sheng_speaker_pcm_process` 和 `sheng_speaker_pcm_close`。上层确认内置扬声器音乐路由后，向 open 提供资产目录、48000 Hz、输入和输出的 Android native positional mask、通道上限、原厂音量索引、dB 和 bank。输入支持 `0x3`（stereo）、`0x3f`（5.1 back）、`0x63f`（7.1）、`0x2d63f`（7.1.4）。输出固定为 `0x3`。逐声道顺序见 `mapping/REPORT.md`。

每次 process 传入 480 帧交错 float，输入样本数必须等于 `480 × 输入宽度`，输出容量至少 960 个 float。每个输入声道按 mask 位序转为连续 480 样本的 S32 平面。转换乘以 −2³¹、向零截断并饱和，`+1` 映射到 `INT32_MIN`，`−1` 映射到 `INT32_MAX`。核心通道实参取输入宽度与显式上限（2、4、6、8、12）的较小值。核心使用前面相应数量的平面，忽略其余声道；调用者仍须提供完整输入。返回时从左右两个 S32 平面按 −2⁻³¹ 缩放并交错写回。支持同址处理。

块长、容量或非有限输入错误返回 `-EINVAL`，输出和滤波历史保持原值。核心处理失败后须关闭实例。适配层在 open 中分配工作缓冲，逐块同步返回，没有新增排队块。核心内部延迟与真机回调执行时间尚未测定。任意长度的 Android float 回调仍需上层拼块和处理尾部。

## 既有直接核心和流式接口

`speaker.h` 接受固定四路原始 S32 块。每块 1,920 个输入、960 个输出，输入输出均保持 AudioX 原始缓冲顺序，允许同址。该入口保留原调用者的姿态参数和样本语义。

`stream.h` 将上述原始 S32 块按任意长度分批收发。API 中一帧计四个输入或两个输出 S32 字，跨回调按字序拼块和排出，不做声道转置。Android 交错 float 调用者使用 `speaker_pcm.h`。容量以双声道帧计，调用方提供独立缓冲区或同起始地址的缓冲区。流式层在 48 kHz 下增加固定 480 帧（10 ms）延迟，首块输出静音。回调内使用实例预分配的缓冲区。

结束输入后，以正容量重复调用 `sheng_speaker_stream_drain`，直到 `written` 为零。非空流总共排出 480 帧，空流排出零帧。最后的不足块只补零计算一次，保留对应真实帧的输出。若需额外的算法混响尾音，在 drain 前显式送入所需时长的四声道静音。提前关闭会丢弃积压，下一会话重新 open。原厂核心内部延迟另计。

## 资产与控制

只读目录对应原厂 `/odm/etc/spatializer`。在固定版本 `libOplusSpatializerAidl.so` 中，内部 device ID 0 进入扬声器分支。首次加载时 `0x107588` 至 `0x1075c8` 选择表项 1，即 `SPK_MOVIE_lvl`。`0x107624` 至 `0x107638` 根据 bank 选 1–5 或 6–10。每个文件 56,280 字节，送给核心的前缀长 53,208 字节。音乐服务 0 使用 199,580 字节的 `SPAT_AUDIOX_ROOMMODEL_MUSIC_SPK.bin`。`inputs.sha256` 固定了十份调音文件、一个模型、原包两份计算库及用于对照的原厂 AIDL 库。运行时由部署者校验来源和 SHA，open 检查文件类型与精确长度。

原厂 speaker 参数 `0x100100be` 携带 32 位音量索引，`0x100100c2` 携带 float dB。索引 0–3、4–7、8–11、12–14、15–16 分别对应五档。上层显式提供音量索引、dB 与 bank。Android 音量到 OPPO 索引、平板方向到 bank 的系统映射尚待验证。实例使用固定姿态、固定音量。切换时重新打开会重建滤波状态。

## 复验

在 sheng 源码所在 WSL 运行 `bash verify.sh /mnt/e/XiaomiPad6SProPort6.18-artifacts/reports`。脚本在本目录新建隔离的 `out.*`，交叉编译静态库与对照程序，使用 QEMU 的独立 `/odm` 视图读取已校验的资产。`ANDROID_BUILD_TOP` 和 `SHENG_BUILD` 可指定已有 Android 源码和分离的历史构建产物。仅复用其工具、CRT 与运行库。

对照端直接执行原包的 `setParamforSpeaker`、`getMusicRoomModelSPK`、`oplus_algo_spat_audiox_loadpara` 和 `oplusAlgoSpatProcess`。测试夹具只构造这些函数读取的静止 speaker 会话字段，私有偏移限于固定哈希的参考程序。两边各自初始化、选档、加载资产并运行核心。逐块比较所有输出样本，记录输出 SHA，再比对 `verification.json`。全零输入、四路逐个激励、同地址处理、容量拒绝和连续尾块均在对照中覆盖。

该测试到原厂块处理入口为止。产品路由、系统格式协商、实机声压和物理扬声器分配均未测量。

从本目录运行 `bash mapping/replay.sh /mnt/e/XiaomiPad6SProPort6.18-artifacts/reports pcm` 验证 Android float 入口。它直接运行固定哈希原厂库的 `processforAidl`，将最终 stereo float 与候选逐位比较；`pcm-results.json` 和逐配置日志保存在当次 `out.mapping.*`。省略 `pcm` 会运行逐声道映射探针。两种测试分别覆盖最终写回和核心输入观察。
