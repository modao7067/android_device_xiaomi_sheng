# sheng 音质音效维护包 · v62

适用于小米平板 6S Pro 12.4（sheng），PixelOS Android 17 R2，产品 `custom_sheng-cp2a-userdebug`。交付形式是设备树源码补丁，需要完整的同底包构建环境。参考机 B 槽通过 AVB、green、Enforcing，完整摘要和四个音频相关分区的 SHA-256 见 `release.json`。统一设置入口为「设置 → 提示音和振动 → 音质音效」，应用 `org.lineageos.sheng.dolby` 为 3.0.13（62）。

## 从同底包复建

准备 Linux、Git、Python 3、GNU coreutils、unzip 和这版 ROM 的 Android 17 构建依赖。设备树基点 `d04479ab57a82ca336095a68cb58524cca525cbc`，音频集成参照 `2470328dce1b433aca37566d0ff5c92681202da5`，配套 `vendor/xiaomi/sheng` 版本见 `release.json`。先按随包外部 SHA-256 核对 ZIP，在新目录解开。下例 `KIT` 指解包目录，`TOP` 指维护者自己的干净 ROM 工作副本，`V62_VENDOR` 指有权使用的 v62 原始 vendor 分区只读解包根（可用合法取得的同版本 OTA 提取）。

```sh
set -eu
cd "$KIT"
sha256sum -c SHA256SUMS
cd "$TOP/device/xiaomi/sheng"
test "$(git rev-parse HEAD)" = d04479ab57a82ca336095a68cb58524cca525cbc
test -z "$(git status --porcelain)"
git apply --check "$KIT/audio.patch"
git apply "$KIT/audio.patch"
b=interfaces/compat/bose/headphones
hp=interfaces/compat/oppospatial/headphones/assets
mkdir -p "$hp"
install -m 644 interfaces/compat/oppoassets/HP_MUSIC_ANALOG.bin "$hp/HP_MUSIC_BLUETOOTH.bin"
install -m 644 "$V62_VENDOR/etc/dolby/sheng-bose-programs.sql" "$b/programs.sql"
sha256sum -c "$KIT/source.sha256"
git submodule update --init interfaces/compat/viper/driver
test "$(git -C interfaces/compat/viper/driver rev-parse HEAD)" = eb65772bb01ef9040f8be034bd9315460f31394c
```

`source.sha256` 包含补丁修改文件和两项自备资源。c17 这版模拟与蓝牙参数文件实测字节相同，也可从供体 ODM 的 `etc/spatializer/HP_MUSIC_BLUETOOTH.bin` 提取，SHA-256 `7bbc67bf70e53bb86e9ab5a418586c0ad44d7b947407298ed889483c79bc0e6f`。Bose SQL 是 sheng 原厂 DMS 导入后的五张表增量。已有参照提交的维护者可直接取该提交的 `programs.sql`。也可用 `make_fixture.py SHENG_XML MYRON_XML FIXTURE_XML` 校验两份合法取得的 DAX 配置，在隔离的 sheng DMS 3.6 离线导入环境中用 fixture 初始化临时库，再用 `python3 "$b/export_programs.py" IMPORTED_DB > "$b/programs.sql"`。用同一清单校验。fixture 仅供生成，设备上使用本机 DAX 配置。包内没有用户 SQLite 数据库。

按同版设备树 `proprietary-files.txt` 和 `extract-files.py` 从获授权的 sheng ROM 提取 vendor。已有同底包 vendor 源码的维护者，在**自己的副本**执行 `python3 tools/postprocess_vendor.py "$TOP/vendor/xiaomi/sheng"`，核对生成 `Android.bp` 中 DMS、DAP、pregain、volume 四个 arm64 模块的 filegroup 和私有依赖。ViPER 由已有上游子模块获取，供体文件沿用各自的提取清单与授权。分享包仅含设备集成源码差异、八个现有构建差量和校验资料。

在自己的构建主机上使用新 `OUT_DIR`，从 ROM 根目录进入已配置的构建环境。首次出包按产品目标构建，已有独立产物时可用下列模块名作局部检查。实际签名使用维护者自己的 platform、OTA 及 AVB 配置，APK 与特权白名单同属 product。整包发布按同底包分区大小、SELinux 标签、VINTF 和 AVB 链验证。

```sh
cd "$TOP"
export OUT_DIR="$TOP/out-sheng-audio-v62"
test ! -e "$OUT_DIR"
source build/envsetup.sh
lunch custom_sheng-cp2a-userdebug
m ShengDolby sheng-bose-import libsheng_audio_vndk33 libsheng_misoundfx \
  sheng_harman_speaker_forte sheng_harman_speaker_bank sheng_harman_headphone_bank \
  libsheng_histen_speaker_effect libsheng_histen_headphone_effect sheng-histen-hpd \
  libsheng_oreality_effect libsheng_oreality_speaker_effect libsheng_oppo_spatializer_effect \
  libsheng_viper_re libsheng_viper_cure
# 完整产品在维护者构建机执行
m
```

## 音效、版本来源与安装路径

| 功能 | 来源和产品接入 | 已有验证与复核方法 |
|---|---|---|
| 杜比 | sheng OS3.0.303.0.WNXCNXM，DMS 3.6.0、DAP、ODM `etc/dolby/dax-default.xml`。`interfaces/compat/dolby/v33` 用固定父件生成四个音频客户端与 `vendor/lib64/hw/libsheng_audio_vndk33.so`。视频继续链接 `libshgdolby_foundation.so`。 | 同时检查四件的 `DT_NEEDED`、新旧两个 runtime、DMS 服务的 init/VINTF 及 DAP UUID。Settings 的杜比、Bose 共用这套原厂引擎。 |
| 小米音效 | sheng 原厂 MiSound，`interfaces/compat/misound` 安装 `vendor/lib64/soundfx/libmisoundfx.so` 和 `vendor/lib64/libsheng_misound_v33.so`。使用本机 ODM 标定。 | 在真实媒体路由核对 MiSound 实例及音乐/电影模式。系统均衡器另有独立控制。 |
| 哈曼卡顿 | Mi 10S（thyme）音乐场景映射到 sheng MiSound、Forte 和音色库。`configs/audio/harman/Android.mk` 从 sheng vendor 中三份原始 ODM 文件重建 Forte、外放库和耳机库，规则固定父子 SHA；`BoardConfig.mk` 排除重复安装。 | v62 外放和 REDMI Buds 8 Pro 的 AAC/SBC 已验证场景 4→7→4；外放重开会话仍读到 7。默认 LHDCv5 按路由禁选。六颗功放的逐颗声学响应超出此验证。 |
| Bose | Redmi K90 Pro Max（myron）经典模式，耳机供体 OS3.0.310.0、DMS 3.9.1。`custom_sheng.mk`、`interfaces/compat/bose/headphones` 安装 vendor SQL、`bin/hw/sheng-bose-import`、init rc。`post-fs-data` 在 HAL 前以 media 身份执行原厂初始化和幂等事务。保留设备树 `hal_sheng_dolby_default_exec` 标签。 | 已验外放三档。ea6fbe92 的红米 A2DP 同一会话 89、I/O 85、DAP 19，端口 4 依次为 9/super_bass、10/super_loudness、3/default_bluetooth。GEQ、耳机 IEQ/对白有实读，退出七端口恢复，三服务 PID 保持。范围限该路由与这些参数。 |
| Huawei Histen | 外放由 `histen/direct` 的 ODM core、表和 speaker effect 运行原厂 SCENE_MUSIC，`histen/service` 定义备用服务。耳机来自 HarmonyOS7.0.0_TestBeta，`histen/headphones/inputs.tsv` 给出 system/vendor 提取路径和摘要。vendor 的 hpd、musl worker、HVS 库和 HRIR/reverb 资源配合 ODM 耳机 effect 与设备后处理注册，音乐场景 40314。 | 外放有实播记录；耳机生产链离线两种回调均匹配 1957 块，历史 A 槽有湿块增长。复验当前 B 槽普通播放器应记录活动 A2DP、设备后级和连续增长的 wetBlocks；仅 ready 或 UUID 注册不能证明湿声。 |
| OReality | OPPO c17 的 AudioX/MNN。`oppoaudio/extract.py --odm ODM_ROOT --profile oreality NEW_DIR` 按 `inputs.tsv` 核验，speaker 取 `--profile speaker`。`oppoassets` 安装 ODM 库、耳机 HP_MUSIC、房间模型和五档扬声器音乐参数。普通外放和耳机各有独立 insert。 | 查 ODM 两个 `libsheng_oreality*effect.so`、两份 XML 的 UUID、实际选中路由和音量档，离线用设备树 `verify-oreality.sh` 对照原厂 PCM。 |
| OReality 空间音频 | `oppospatial` 单独生成 `odm/lib64/soundfx/libsheng_oppo_spatializer.so`。ODM `etc/spatializer` 同时提供外放与蓝牙库表。`bluetooth_qti` spatial mixPort、SKU 主策略和 system_ext 属性共同决定输出。v62 的详情开关面向已识别耳机。 | 红米 A2DP 详情开关有生效、关闭记录。检查对应 spatial output 句柄与处理帧增长，断开耳机检查灰显。只覆盖固定头位；头追踪未验。 |
| 风蛇（ViPER） | `AndroidAudioMods/ViPERFX_RE` 固定子模块 `eb65772…`，外放适配编译标记 0.6.1。`interfaces/compat/viper` 安装 ODM 的 `libsheng_viper_re`（扬声器校正 65603）、`libsheng_viper_cure`（耳机 Cure 65581/65582）；普通 A2DP 需要端点授权。上游归属见设备树 README。 | 外放实播有 Enabled/Active；Cure 工厂可创建独立实例，离线三档与关闭结果和上游一致。Cure 验证不含 VHE 五曲线。 |

## 比对安装结果

`installed.sha256` 按实装文件记录小写分区相对路径。将只读解包的 `product/`、`vendor/`、`odm/` 放到同一目录，在该目录执行 `sha256sum -c "$KIT/installed.sha256"`。同版签名参考件应全部通过。独立构建时 APK 的签名、ELF 的工具链与 build ID 均可能改变摘要，此时逐项核对包名、版本、权限、ELF 依赖和实际路由。系统属性在 `release.json`。SKU 主策略源码与实装仅有一处注释措辞不同，XML 元素与属性相同，源码及实装的原始字节摘要分别保存。Histen 的完整产品规则还声明外放备用服务，实装清单按 v62 镜像实际存在的文件列出。

两份注册表 `vendor/etc/audio_effects.xml`、`vendor/etc/audio/sku_kalama/audio_effects.xml` 在实装中 SHA 相同；保留同底包已有 UUID。核对 `product/priv-app/ShengDolby`、`etc/permissions` 和 `etc/default-permissions`，以及 system_ext 的 `transaural=false`、`binaural=true` 和 property contexts。维护者验收时用同一普通播放器分别记录外放/耳机的活动输出、会话、effect、参数及服务 PID，切回默认后复读，恢复音量与路由。源码回退使用保留的同底包工作副本。
