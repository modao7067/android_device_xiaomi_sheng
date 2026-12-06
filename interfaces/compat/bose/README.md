# K90 Pro Max 外放选择器

`selector.json` 将 myron OS3.0.20.0 MiSound 的经典／均衡选项映射到 sheng 的 `audio_effects.xml` 实现 UUID。`myron-reference.resources` 中资源 `0x7f120029` 对应经典、`0x7f120027` 对应均衡。`myron-reference.dex.txt` 的 `y.l.F0(String)`（`0x594844` 至 `0x5948fa`）把经典映射到 `dolby`，均衡映射到 `misound`，调用激活接口。映射供设备树后续接入，当前产品没有读取它。

在 E 盘 `reports/myron-sheng-speaker-profiles-20261206` 目录中执行下列命令，比对 K90 OS3.0.310.0 ODM 与 sheng 原厂 ODM、vendor 的常规 DAX。脚本校验三个输入的 SHA-256，将各自的扬声器节目字段、IEQ 曲线和逐点相同的预设 ID 写到标准输出。

```sh
python3 "$SHENG/interfaces/compat/bose/audit_dax.py" myron-310-odm-dax.xml sheng-odm-dax.xml sheng-vendor-dax.xml
```

`SHENG` 为设备树绝对路径。三份配置的详细、均衡、温暖曲线各 20 个点，均已匹配。K90 Default 使用 IEQ 引用 2、关闭、量 6；对白增强量为 3。sheng 原厂外放节目使用的对白增强量为 4、6、8、9。数值集合仅描述原厂配置。K90 的 classic 分支没有提供 DAX 文件或节目 ID，balance 分支也没有提供 MiSound 外放资源索引。为 classic 指定 Voice 或复制 K90 的端点补偿、峰值及功放校准均缺少依据。

## OS3.0.310.0.WPMCNXM 的选择与节目路由

同版 MiSound 将 `bose_effect_id` 存为界面索引。`bose_effect_select_text[0]` 选 classic，`[1]` 选 balance。两者分别调用 `AudioEffectCenter.setEffectActive("dolby", true)` 和 `setEffectActive("misound", true)`。K90 ODM 注册的 `dap_hw` 和 `misoundfx` 实现 UUID 分别与 sheng 的 `dap` 和 `misoundfx` 对应。

在 Qcom presenter 路径上，选择会更新 `effect_implementer`。系统观察者在 super effect 受支持且控制器就绪时将当前 `super_effect_type` 交给对应引擎。控制器对相同 type 跳过重复更新。`Bass_Boost` 和 `Clear_Voice` 对应 donor helper 值 1 和 2，K90 常规 DAX 的同号节目分别叫 `Bass` 和 `Loudness`。多场景策略启用时，其他 type 在 Dolby 常规策略 helper 中返回 -1，调用方跳过显式设置。另有独立空间化路径。

K90 在 MiSound profile 发生变化时用 Android 效果参数 31 携带值 0、1 或 2。sheng 现有 `libmisoundfx.so` 在 `MiSound_command` 中用 1..27 分派 SET_PARAM，31 走返回 0 的空分支。兼容元数据仅可用于引擎选择，节目 ID 及 K90 的底层参数不能从 UUID 相同推出。

在设备树根运行下列命令，可直接从固定哈希的原厂输入回放两个 profile 分支表、效果注册和 sheng 参数边界。

```sh
python3 interfaces/compat/bose/audit_selector_route.py /mnt/e/XiaomiPad6SProPort6.18-artifacts/reports/bose-myron310-route-20261206
```

### 经典外放的配置与实机端口验收

`tests/replay_apk.py <MiSound.apk> <aapt2>` 回放固定版本 APK 的偏好回调。`Bass_Boost` 是 `speffect_bass_boost` 的值，不是点选 `bose_effect_selector` 本身的结果。仅观察到经典选中 Dolby 不能确定用户选择了哪一个节目，也不能证明存在一个独立的 Bose Android effect。

`tests/verify_classic.py <myron-sheng-speaker-profiles 目录>` 对照扬声器节目中的三个候选配置，验证只有指定扬声器的用户参数被改变；逐字节检查保留耳机、设备校准及注释。**这些配置未装入产品**。

sheng 实机档案 `bose-port-20261207-001639` 覆盖原厂 DMS opcode 2 的显式端口读写。DMS 内置扬声器为 port 0，有线耳机为 3，蓝牙为 4。早先 `bose-dap-read-20261207-001014` 的外放与 A2DP 普通 getter 返回相同，两组数值本身无法识别端口。opcode 1 没有显式端口字段。

三节目实验前后的策略快照均显示外放媒体 session 289、I/O 21、Android 设备端口 3、DAP effect 11（效果 session 0）。下表每组三元组依次为 IEQ 模式 104、对白增强开关 105、对白增强量 108，取自 `classic.txt` 的扬声器行。

| 节目 | sheng profile | 原值 | 应用后 | 恢复后 |
|---|---|---|---|---|
| Default-reference | 0 Dynamic | 0, 1, 4 | 0, 1, 3 | 0, 1, 4 |
| Bass_Boost | 2 Music | 2, 0, 6 | 2, 1, 3 | 2, 0, 6 |
| Clear_Voice | 2 Music | 2, 0, 6 | 0, 1, 5 | 2, 0, 6 |

每个节目的 APPLIED 矩阵中，端口 1 至 6 的这三个字段均保持各自基线；RESTORED 的 21 项全部回到基线。早先独立 `trial.txt` 也记录了 profile 0 的 108 从 4 到 3 再到 4。`classic-after-release.txt` 在控制释放后以 `control=false`、同一 effect ID 再读到 profile 0 和其全部 21 项原值。profile 2 的恢复证据来自控制期间的矩阵。音质音效页的「Bose → K90 经典扬声器模式」通过 `BoseClassic` 在已验证的内置扬声器上应用这三组设置。使用者可选择默认、低音增强或清晰人声。切到蓝牙时会恢复进入前的扬声器设置，暂停该模式。实播验收通过音频策略和端口读回确认模式，未作两台设备间的声学等效测量。

在设备树根目录，以该实机档案目录为参数执行只读回放。脚本核对实验日志、前后路由、探针构建回执和 JAR 身份，逐项比较三个阶段的矩阵。

```sh
python3 -B interfaces/compat/bose/tests/verify_classic_port_trials.py "$REPORTS/bose-port-20261207-001639"
```
