# K90 Pro Max 外放选择器

`selector.json` 将 myron OS3.0.20.0 MiSound 的经典／均衡选项映射到 sheng 的 `audio_effects.xml` 实现 UUID。`myron-reference.resources` 中资源 `0x7f120029` 对应经典、`0x7f120027` 对应均衡。`myron-reference.dex.txt` 的 `y.l.F0(String)`（`0x594844` 至 `0x5948fa`）把经典映射到 `dolby`，均衡映射到 `misound`，调用激活接口。映射供设备树后续接入，当前产品没有读取它。

在 E 盘 `reports/myron-sheng-speaker-profiles-20261206` 目录中执行下列命令，比对 K90 OS3.0.310.0 ODM 与 sheng 原厂 ODM、vendor 的常规 DAX。脚本校验三个输入的 SHA-256，将各自的扬声器节目字段、IEQ 曲线和逐点相同的预设 ID 写到标准输出。

```sh
python3 "$SHENG/interfaces/compat/bose/audit_dax.py" myron-310-odm-dax.xml sheng-odm-dax.xml sheng-vendor-dax.xml
```

`SHENG` 为设备树绝对路径。三份配置的详细、均衡、温暖曲线各 20 个点，均已匹配。K90 Default 使用 IEQ 引用 2、关闭、量 6；对白增强量为 3。sheng 原厂外放节目使用的对白增强量为 4、6、8、9。数值集合仅描述原厂配置。K90 的 classic 分支没有提供 DAX 文件或节目 ID，balance 分支也没有提供 MiSound 外放资源索引。为 classic 指定 Voice 或复制 K90 的端点补偿、峰值及功放校准均缺少依据。
