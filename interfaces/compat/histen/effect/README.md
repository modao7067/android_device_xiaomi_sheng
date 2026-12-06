# sheng Histen 扬声器 insert

模块 `libsheng_histen_speaker_effect` 生成 `libsheng_histen_speaker_effect.so`，安装子目录为 ODM 的 `lib64/soundfx`。实现 UUID 为 `20cc2639-f52a-44e0-916b-7beead839d54`，type UUID 为 `5e59b162-ce5e-4420-b601-d53df8dc3a90`。调用方协商 48 kHz、双声道交错 PCM float，使用 `SET_DEVICE` 通知内置扬声器或 speaker-safe 路由。其它路由及未知路由输出当前 dry。

每个启用的扬声器 effect 拥有专用 worker。它连接 `/dev/socket/sheng_histen`，先完整交换一块静音预热同一个原厂实例，之后按 240 帧（1920 字节）连续收发。每次重连重新预热。wet 路径按本轮启用后实际收到的最大回调设定延迟。240 帧回调延迟 960 帧（20 ms），960 帧回调延迟 1920 帧（40 ms），1920 帧回调延迟 2880 帧（60 ms）。四块及以上的大回调预留一整批加 20 ms，历史缓冲上限 32 块；连续播放期间保留已选延迟，首次就绪前保留实时 dry。收到准确匹配序号的完整结果时，按 240 帧线性淡入。丢失匹配时先从对应时点的延迟干声淡回当前输入。切换时会在一块时间内混合两个时间点的声音。

请求和回复分别使用容量为 32 块的单生产者/单消费者队列。超期回复会丢弃，实时端仅尝试入队。worker 发现输入序号跳变、短包 EOF 或超时后关闭连接，间隔 100 ms 重连。预热往返预算是 2500 ms，正常块为 50 ms。等待可被 stop 事件唤醒。音频回调支持直写、累加和同缓冲，需外部提供缓冲时沿用 legacy provider 合同。控制与 process 同时进入时，process 可返回 `-EAGAIN`。

DISABLE 时，末块不足 240 帧会在内部补零。保持原路由继续调用 process 可按已选延迟排出已收输入的流水线，随后返回 `-ENODATA`。需要算法自然混响尾音时，调用者可在 DISABLE 前送入静音。RESET、重建连接和离开扬声器路由均会重置相应的处理状态。

在 WSL 运行 `bash build.sh` 可在本目录创建隔离的 `out.*`，使用设备树对应的 AOSP clang 和 bionic 编译插件与 AELI 回放器。以 root 执行 `bash verify.sh <该输出的绝对路径>`，测试会在私有挂载命名空间中建立同名 socket，用非特权进程运行经清单校验的原厂 renderer。每个连接实际送入的 PCM 会由另一个原厂实例独立回放，测试核对连接内容与源音频连续性、原厂输出、插件输出和回调时长。结果写入该输出下的 `results.json`。
## UI 读取 renderer 就绪状态

在已启用的同一个 AudioEffect 实例上调用 `getParameter(0, int[1])`。该 Java 重载返回读取的整数个数。返回值等于 `1` 且数组首元素为 `1` 时，该实例当前的扬声器连接已完成整块静音的原厂往返；`0` 表示尚未就绪、已掉线、已经禁用或当前为其它路由。预热和重连异步进行，UI 刷新时需重读该值。单块 wet 是否及时进入混音还取决于回复到达时刻。

key 0 的 legacy `EFFECT_CMD_GET_PARAM` 键和值均为 native-endian 4 字节整数。常规请求 `psize=4, vsize=4`，支持框架的 16 字节请求和 HIDL 的 20 字节请求，成功回复占 20 字节，最后 4 字节为状态。`SET_PARAM` 不接受写入。状态查询只读实例原子状态，无需获取 process 使用的控制锁。
## 同一实例读取外放 wet 块数

只读 key `1` 的键占 4 字节，值占 8 字节，依次为低、高两个 native-endian 32 位字。持有对应 AudioEffect 实例且已有参数访问入口的调用方可通过 `getParameter(1, words)` 读取。Java `int[2]` 重载成功时返回 `2`。插件查询使用无锁原子快照；无需访问音频服务 socket。

```java
int[] words = new int[2];
if (effect.getParameter(1, words) == 2) {
    long blocks = ((long) words[1] << 32) | Integer.toUnsignedLong(words[0]);
    // Compare two snapshots taken during playback on the same enable and route.
}
```

每完整交付 240 帧，且有对应序号的原厂回复参与混音时，只有至少一个样本的 wet 分量（淡入时含权重）和写入输出的样本同时为有限值且绝对值均达到 `1e-5`（−100 dBFS），才计一块。诊断门限仅用于计数，不修改 PCM。预热、干声回退、不足 240 帧的末块及服务离线期间的纯干声均不计。计数在新建实例、INIT、成功进入新一轮 ENABLE、RESET、进入或离开扬声器路由时清零。DISABLE 保留计数，排空时完整交付的合格块继续累计。连接重建不清零。上限为 `UINT64_MAX`。

在普通播放器持续播放已知非静音素材期间，先读 key 0 确认预热，再间隔数秒读取 key 1 两次。每秒有 200 个 240 帧块。对齐起止回调且处于稳定 wet 的音流，增量应接近该时间段的块数。`AudioEffect` 的整数 `getParameter` 在本树标为 `@hide / @TestApi`；上述调用适用于已有可用参数访问入口的客户端。计数的观测点是内置扬声器路由上的 effect 输出缓冲；下游音量、后级静音和物理声压需分别观测。