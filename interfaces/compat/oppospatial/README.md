# sheng 的 OPPO 扬声器 Spatializer 核心

`libsheng_oppo_spatial_speaker` 是设备专属 AArch64 静态库。最终使用者需链接清单指定的 `liboplus_audiox.so` 并提供经校验的原厂资产目录。`speaker.h` 提供 open、process、close。每个实例服务一个扬声器音乐会话，调用者串行使用它，并以空指针接收新实例。

每块为 48 kHz、480 帧的交错 S32。传入 1,920 个样本，接收 960 个样本。允许输入输出共用内存。其他帧数返回 `-EINVAL`，不消耗输入。调用者负责短块拼接和尾部补零。错误后的处理实例应关闭。这里交付的是固定配置的算法接口；进行 Android effect 协商、实时音量切换和跨档淡化需要上层适配。

## 流式外放接口

`stream.h` 将同一个核心用于任意长度回调。`sheng_speaker_stream_process` 每次消费 N 帧交错四声道 S32，并写 N 帧交错双声道 S32。容量以双声道帧计，调用方提供独立缓冲区或同起始地址的缓冲区。流式层在 48 kHz 下增加固定 480 帧（10 ms）延迟，首块输出静音。回调内使用实例预分配的缓冲区。

结束输入后，以正容量重复调用 `sheng_speaker_stream_drain`，直到 `written` 为零。非空流总共排出 480 帧，空流排出零帧。最后的不足块只补零计算一次，保留对应真实帧的输出。若需额外的算法混响尾音，在 drain 前显式送入所需时长的四声道静音。提前关闭会丢弃积压，下一会话重新 open。原厂核心内部延迟另计。

## 资产与控制

只读目录对应原厂 `/odm/etc/spatializer`。在固定版本 `libOplusSpatializerAidl.so` 中，内部 device ID 0 进入扬声器分支。首次加载时 `0x107588` 至 `0x1075c8` 选择表项 1，即 `SPK_MOVIE_lvl`。`0x107624` 至 `0x107638` 根据 bank 选 1–5 或 6–10。每个文件 56,280 字节，送给核心的前缀长 53,208 字节。音乐服务 0 使用 199,580 字节的 `SPAT_AUDIOX_ROOMMODEL_MUSIC_SPK.bin`。`inputs.sha256` 固定了十份调音文件、一个模型、原包两份计算库及用于对照的原厂 AIDL 库。运行时由部署者校验来源和 SHA，open 检查文件类型与精确长度。

原厂 speaker 参数 `0x100100be` 携带 32 位音量索引，`0x100100c2` 携带 float dB。索引 0–3、4–7、8–11、12–14、15–16 分别对应五档。上层显式提供音量索引、dB 与 bank。Android 音量到 OPPO 索引、平板方向到 bank 的系统映射尚待验证。实例使用固定姿态、固定音量。切换时重新打开会重建滤波状态。

## 复验

在 sheng 源码所在 WSL 运行 `bash verify.sh /mnt/e/XiaomiPad6SProPort6.18-artifacts/reports`。脚本在本目录新建隔离的 `out.*`，交叉编译静态库与对照程序，使用 QEMU 的独立 `/odm` 视图读取已校验的资产。`ANDROID_BUILD_TOP` 和 `SHENG_BUILD` 可指定已有 Android 源码和分离的历史构建产物。仅复用其工具、CRT 与运行库。

对照端直接执行原包的 `setParamforSpeaker`、`getMusicRoomModelSPK`、`oplus_algo_spat_audiox_loadpara` 和 `oplusAlgoSpatProcess`。测试夹具只构造这些函数读取的静止 speaker 会话字段，私有偏移限于固定哈希的参考程序。两边各自初始化、选档、加载资产并运行核心。逐块比较所有输出样本，记录输出 SHA，再比对 `verification.json`。全零输入、四路逐个激励、同地址处理、容量拒绝和连续尾块均在对照中覆盖。

该测试到原厂块处理入口为止。产品路由、Android float/S16 协商、实机声压和物理扬声器分配均未测量。
