# Bose 耳机预设与 sheng 常规 profile 的接口对照

在已核对的 sheng 调用方、厂商接口和归档中，两个节目都缺少按 profile 读取、写入并恢复 `advanced_headphone_virtualizer_rendering_config` 的接口契约。两个节目要求 `103,32603,11305,5079,0,3,3,3`。原厂 0–8 九个 profile 逐项比较均不匹配。该字段属于 `profiles`，作用域覆盖整个 profile。即使端口 tuning 成功切换，也不能用该读回来确认这八项。

## 原厂基线和完整差异

常规候选是 Dynamic 0、Movie 1、Music 2、Custom 3、Voice 8。4–7 是空间化配置，脚本也列出它们供核对。以 Music 2 作为对照，是因为正式 Bose 配置沿用了它的 speaker 和 other 端点。下表列出 Music 与任一目标不同的所有声音字段。GEQ 引用按实际指向的频点与增益比较。原厂 Music 与两个目标的 20 点 GEQ 和非耳机端点均相同。`default` 和 `custom` 两套初始数据的比较结果一致。用户修改过的值必须另外读取。

| 作用域 / 字段 | Music | 低音 | 人声 | 离线接口证据 |
|---|---|---|---|---|
| profile / advanced_headphone_virtualizer_rendering_config | 103,32568,11164,5090,0,3,3,3 | 103,32603,11305,5079,0,3,3,3 | 同低音 | 缺少八项向量的成对读写 |
| profile / headphone_virtualizer_mode | 0 | 2 | 2 | donor 101 为耳机虚拟化控制，已见布尔封装，不能证明支持此模式枚举 |
| profile / mi_adaptive_virtualizer_steering_enable | 0 | 1 | 1 | 缺少按 profile 读写 |
| profile / mi_surround_compressor_steering_enable | 0 | 1 | 1 | 缺少按 profile 读写 |
| profile / reverb_suppression_amount | 9 | 0 | 0 | donor 115 有 ReverbReductionAmount，缺少 sheng 此字段的同作用域读写证据 |
| headphone / selected_ieq_preset_id | 2 | 2 | 3 | sheng 104 是 IEQ 模式，可按端口读，已存写入与恢复记录限外放 |
| headphone / dialog_enhancer_amount | 6 | 3 | 4 | sheng 108，端口证据同上 |
| headphone / dialog_enhancer_enable | 0 | 1 | 1 | sheng 105，端口证据同上 |
| headphone / headphone_virtualizer_steerer_source_distance | 4 | 24 | 24 | 缺少常规耳机端点读写，空间化监听距离使用另一条路径 |
| headphone / ieq_amount | 8 | 7 | 9 | sheng 端口 107 → 内部 39，Music 2 有线、蓝牙、USB 共用一个值，已按端口写入、读回并恢复 |
| headphone / mi_dialog_enhancer_steering_enable | 0 | 1 | 1 | 缺少端口读写，105 只对应对白增强开关 |
| headphone / virtual_bass_enable | 0 | 1 | 0 | donor 112 有 VirtualBassEnable，缺少 sheng 耳机端口成对证据 |
| headphone / volmax_boost | 16 | 16 | 24 | sheng 内部 96，Music 2 耳机模型读回 16；普通 profile 端口 API 的 100–116 槽中没有对应项 |
| headphone / volume_leveler_enable | 0 | 1 | 1 | donor 103 有 DolbyVolumeLevelerEnable，缺少 sheng 耳机端口成对证据 |

## 端口 tuning 与恢复边界

有线、蓝牙、USB 的 DMS 端口分别为 3、4、5。归档 `sheng-bose-vendor-2f1ae6e8.3ZuHxUzN/evidence/upgrade.context.log` 记录了这三个端口各自对 `super_bass`、`super_loudness` 的选择以及切回默认的结果。`BoseHeadphones.java` 使用每端口的可选列表、当前 tuning 名、选择和名称读回。恢复对象应是选择前读到的端口和名称，用户原先可能已选择其他 tuning。全局选中 profile 也须独立记录。原有 `port:profile:tuning` 日志无法恢复常规 profile 内被修改的字段。

sheng `StockDms.java` 提供原厂 profile 选择与查询、若干 profile 参数、104/105/108 的端口读取和外放写入。`bose-port-20261207-001639/classic.txt` 记录了外放写入、各端口读回和外放恢复。音效桥的通用整数或向量读写函数本身没有定义上述高级字段的参数号、值域、向量布局或持久化范围。myron OS3.0.310.0 的 `DolbyAudioEffect` 和 `DsParams` 枚举只能佐证 donor API 名称。sheng 厂商 HIDL 2.0 的 `getDapParam`、`setDapParam` 及 `getIntParams`、`setIntParams` 也没有给出这些字段的类型映射。所核对 HIDL 库 SHA-256 为 `983265f7e6fc9004b87a62a4f38b64f3e77b54acc3e24c3609e73df33d8d40aa`。

缺少完整字段快照及恢复契约时，没有可交付的同值运行候选。数据库出厂值不能用于恢复用户原状态。已知一个通用 setter、私有符号或 XML 名称均不足以补全契约。

## 离线复核

从本目录执行 `python3 -B compare_profiles.py /path/to/stock.db`。输入为归档 `bose-headphone/integration.oFt8MT6k/stock.db`，脚本只读打开，正式 SQL 只在内存副本中执行。输出按节目、副本、原厂 profile 和作用域列出全部声音字段差异，每个值对依次为原厂值、目标值。身份和行号不参与声音值比较。端口 tuning 和 IEQ 曲线的逐点校验由上级目录的 `test_program_data.py` 覆盖。

## sheng 原厂 107 与内部 96

在 OS3.0.303.0.WNXCNXM 的 `libdlbdsservice.so` 中，`DatabaseHelper::initParameterNameMap` 使用地址 `0x6d0c0` 的名称指针表。索引 39 是 `ieq_amount`，96 是 `volmax_boost`，97 是 `volume_leveler_amount`。`ParameterAdapter` 构造函数 `0x62068` 生成 17 个策略槽。端口 setter `0x6257c` 和 getter `0x625e8` 均用调用参数号减 100 寻址。槽 107 的描述位于 `0x20540`，四个整数依次为下限 0、上限 16、内部参数 39、个数 1。槽 116 使用内部 97。`DsManager` 的端口 getter 和 setter 在 `0x63f80`、`0x641e8` 检查参数号下限 100。内部 96 不能直接用作这个接口的参数号。

| Music 2 端点 | 端口 | SQLite custom 行 | 原厂模型 IEQ / volmax |
|---|---|---:|---:|
| speaker | 0 内置扬声器 | 14 | 9 / 16 |
| headphone | 3 有线、4 蓝牙、5 USB | 18 | 8 / 16 |
| other | 1 HDMI、2 Miracast、6 other | 16 | 6 / 32 |

复核命令为 `python3 -B native_fields/verify.py /root/sheng-pixelos/diagnostics`，需要可执行 chroot 的 WSL 用户。脚本先通过三个代表端口读取原厂模型的行号及两个字段，并与原厂数据库逐行核对。随后经 `libhwdap` 的 AudioEffect 入口、DMS HIDL 2.0 和原厂服务，只在 Music 2 上写参数 107。每次写入后，分别读取 Music 2 和 Dynamic 0 的全部七个端口。蓝牙写 7、有线写 9、USB 写回 8，三者同步。扬声器写入只改变端口 0。HDMI 写入同时改变 1、2、6。每组均恢复实读初值。

上述 IEQ 值属于 DMS 运行状态。即时抽查的 SQLite 耳机行仍为 8，跨服务重启持久化未验证。`volmax_boost` 的 16/32 来自原厂 `DsContext::getProfileParameter`，该 getter 的作用域为 profile 与端点。现有证据不能给出通过普通端口 API 把耳机 `volmax_boost` 调到 24 并读回的命令。
