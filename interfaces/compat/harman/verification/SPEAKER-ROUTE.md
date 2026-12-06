# sheng 外放：可以命名接收端，不能给 MMS0 索引命名

**判定：四组主接收槽 → 六个功放端点有交叉证据；MiSound5 的 MMS0 索引 0–3 → 这四组槽，尚未验证。** 本报告区分官方静态图、移植系统历史实播、最终声学响应；不把三者拼作同一次测量。`speaker-route.json` 给出输入绝对路径、SHA-256、逐窗口结果。未改音频实现。

## 已能核对的链路

|主槽 ASPRX1|第二接收槽设置 ASPRX2|官方 DTBO：芯片前缀 @ 总线标签:十六进制地址|Pixel 三组完整读数|
|---:|---:|---|---|
|0|4|TRL @ qupv3_se5_i2c:40|On / DSP|
|1|5|BRL @ qupv3_se8_i2c:42|On / DSP|
|2|6|TLH @ qupv3_se5_i2c:41；TLL @ qupv3_se5_i2c:42|两颗均 On / DSP|
|3|7|BLH @ qupv3_se8_i2c:40；BLL @ qupv3_se8_i2c:41|两颗均 On / DSP|

* **板级身份。** 从官方 `OS3.0.303.0.WNXCNXM` 的 `dtbo.img` 按 DT table 条目解码，不按探测顺序分配名称。#47 (`0xb46a74`) 和 #48 (`0xbbeb56`) 均是 `8550 sheng`、miboard-id 8；`__fixups__` 定位 I²C 总线，节点的 `compatible=cirrus,cs35l43`、`reg`、`sound-name-prefix`、`status=ok` 逐一吻合。二者列出 `kalama-mtp-snd-card`、`qcom,tdm-max-slots=4`。同型号字符串的 #49（msm-id 0x258/259）没有这六个节点，不拿来补证。总线标签不是 Linux 动态 i2c-N 编号；前缀不是实测箱体位置或分频曲线。XML 注释中的 CS35L41 不是芯片身份依据。
* **平台配置。** 在私有挂载命名空间只读查看已保存官方 `sheng-os3-sound/{odm,vendor}_a.img`。ODM 指纹 `Xiaomi/sheng/sheng:13/TKQ1.221114.001/OS3.0.303.0.WNXCNXM:user/release-keys`。两分区的 `etc` 下均未找到名含 `platform_info` 的文件；本平台实际证据是 ODM `etc/audio/sku_kalama/resourcemanager_kalama_mtp.xml` 的 `PAL_DEVICE_OUT_SPEAKER`（747 行附近）和 `etc/backend_conf.xml:59`：`speaker → TDM-LPAIF-RX-SECONDARY`，48 kHz、24 bit、4 ch。**不是 TX-SECONDARY**（回采）。静态 overlay 的顶层默认给六颗 DSP RX1/2 分别选 ASPRX1/2，`Channel Swap=Off`；`speaker` 路径 188–213 行覆盖默认关闭状态，开功放并选 DSP。官方 ODM 四份 SKU XML、backend_conf 和 Forte 均与 vendor 提取树及 r2 产品 **ODM** 文件逐字节同身份；不要混用不同的 vendor 基础 mixer 或假定活动挂载必等于编包文件。
* **Forte 的二进制证据。** 原厂 `Forte_acdb_cal.acdb` SHA-256 `d9c2b9bf1281337bebfcaf498b2a9d12bd583f548a86bdf006cf5f8683bde6e4`，非加场景 6 的候选。`POOL+0x1c2838`、`POOL+0x1bc198` 的 `0x08001004` 连接记录，加上 `SCLU/SCDE/SCDO` 明确的 `b0000008 → b0000002` 跨图连接，给出一条静态 MIID 路径（每段都是端口 1 → 2）：`43b1 → 4ad3 → 4616 → 4ac9 → 4174 → 40cc → 4474 → 418e → 4007 → 4433`。这里是**模块端口号而非声道号**。`b0000002` 的无键校准行中，末级 MFC `4474:08001024` = `(48000,24,4,[1,2,4,5])`；TDM sink `4433:0800106a` 的 lane mask 为 2。另从 `MTKL/MTKT/MTLU/MTDE/MTDO/POOL` 解出 `tag c0000004, key a9000000(CHANNELS), MIID 4433, PID 0800101b`：1/2/3/4 声道分别 mask `1/3/7/f`，每帧 **4 槽 × 32 bit**。所以 RX2 的 4–7 是功放寄存器的设置值，不是本条标定有第 5–8 路活动节目。`configure_tdm_ep()` 运行时还会设置接口并可按 group 配置覆盖 mask；未把标定值冒充实播 GET。
* **保存的 Pixel 实播。** `sheng-six-speaker-20261206-1424` 的 `oreality` / `xiaomi` 分别是 AF session 248553 / 249073、port 28 / 33；`sheng-histen-system-acceptance-20261206/check-active` 是 273625 / 27，同目录 `boot-state.txt` 为 `custom_sheng` Android 17。每组都在非 standby 的 speaker 线程中找 `yes` 轨，再按 uid/session/port 与 policy 的 `State: Active` 交叉匹配；三份 `.amps` 的六颗读数与表一致。`dolby.amps` 只有名字，没有值，不能计入。桌面的 `speaker-live-20261206-214028` 另证 AF 18041 / port 110，但没有对应 `.amps`。这些 AF 轨都是双声道 48 kHz，不能用前端 `0x3` 替代后端四声道。读数不是六路独立麦克风测量；模式名也不是 Harman 生效证据。
* **另一个活动 AGM 窗口。** `harman-qdsp-diff-20261206/live-110321/paired.log`：AGM session 125/AIF 31，枚举到 tag `c0001003→43b1`、`c0000039→4174`、`c000003d→4474`、`c0000004→4433`（MID 分别为 `1000a100/07001015/07001015/0700100e`），A109 回读 1。该次是全零 PCM 的活动流，不是上述 `.amps` 同一窗口，不证明可听或模型加载。
* **旋转证据的适用范围。** 设备树 `docs/audio-final-mfc-live-validation.json` 和 `docs/AUDIO.md` 是 11 月 r5 的验证摘要：0/90/180/270 度末级输出标签分别为 `[5,2,4,1] / [4,5,1,2] / [1,4,2,5] / [2,1,5,4]`，有四姿态与六扬声器的用户确认。这不是 12 月 Pixel 或 HyperOS 的逐声道回读，更不是 `43b1` 内部索引表。已查 E 报告、C 工作区实播快照和官方镜像；没有找到**能同时核实官方运行指纹、活动外放、姿态和通道映射**的原厂 dump。`hardware-20261205-2018/audioflinger.txt`、`thyme-audio-20261206-072026/sheng-audio-flinger.txt` 出现移植包名且轨空闲，不能充当此证据。

## 缺口与下一次只读采集（本轮未执行）

在**调用方已确认**的真实内置扬声器播放窗口采集；原厂、Pixel 分开，各姿态单独保存，另留自然暂停时的对照。只取已有工具、现有权限下的 stdout/stderr；不启动播放器、不旋转设置、不推文件，不开调试开关。以下为设备 shell 命令示例，不是部署脚本。

```sh
date; getprop ro.build.fingerprint; getprop ro.vendor.build.fingerprint
cat /proc/asound/cards /proc/asound/pcm
dumpsys input | grep -iE 'SurfaceOrientation|orientation='; dumpsys display | grep -i rotation
dumpsys media.audio_policy; dumpsys media.audio_flinger
for f in /proc/asound/card*/pcm*p/sub*/status; do
  [ -r "$f" ] || continue; echo "$f"; cat "$f" "${f%/status}/hw_params"
done
logcat -d -b all | grep -iE 'TDM-LPAIF-RX-SECONDARY|tdm intf cfg|slt_msk|nslts_per_frm|speaker.swap|0xc000003d|misound_res_spk|agm.*(session|aif)'
```

按 `cards` 确认 `kalama-mtp-snd-card` 的编号（历史 `tinymix` 默认 **0**，不是 AGM AIF 31）。使用已有且支持 `-D/-v` 的 tinyalsa `tinymix`；历史二进制 SHA-256 `9ab7d87a5868936351df07427270bc4e3aade157342c8e855adc2e0801970724`，`mode-stage.txt` 记录过 `/data/local/tmp/sheng-six-speaker-1424`。若该路径不存在，可用系统同语法工具；没有就记录缺项，不部署。每个调用只有一个带空格的控件名，**没有 value 参数**。不要用 `-a` 的枚举选项作当前值。

```sh
card=0                        # 以本次 cards 为准
mix=$(command -v tinymix) || mix=/data/local/tmp/sheng-six-speaker-1424/tinymix
if [ -x "$mix" ]; then
  for u in TLH TLL TRL BLH BLL BRL; do
    for k in 'AMP Enable Switch' 'PCM Source' 'ASPRX1 Slot Position' 'ASPRX2 Slot Position' 'DSP RX1 Source' 'DSP RX2 Source' 'Channel Swap' 'DSP1 Firmware' 'Delta Select'; do
      printf '%s: ' "$u $k"; "$mix" -D "$card" -v "$u $k" || echo READ_FAILED
    done
  done
fi
```

`Delta Select` 是当前产品上可读取的整数控件，并非原厂文件名。不能用它确定已加载的资源。查找会话时应从启动播放器**之前**开始保留 `logcat -b all` 的 `agm_session_aif_connect` 配对记录；不要只按 `-s AGM:I` 过滤，实际的 tag 还含有 API 等后缀。点击播放按钮可额外开启触摸提示音，且各次播放分配的 session ID 不一定相同。等待提示音会话断开，确认音乐 UID 仍 Active，只对唯一剩余的 speaker AIF 连接查询；否则该窗口不能用于归属。

`DSP RX1/2 Source`、`Channel Swap` 和运行固件只描述接收端，不能表明哪个音效模型正工作。本地 AGM tinyalsa 的 `amp_pcm_aif_connect_get()` 是 TODO，`PCM… connect` 的枚举/default 不能证明 FE→BE。优先从同一窗口的日志/已有 AGM 诊断确认 session 和 speaker AIF，严禁以 AF session、I/O handle 或旧数字猜测。已有只读 `read-direct`（哈希 `f4c848687939c5f12ffc398a014dc0f4f9f8717d003095b68d883d0740183ce2`）对应 `sheng-sound-picker-20261206-090839/output-mix/read-direct.c`，曾位于 `/data/local/tmp/sheng-ui.OESscb/read-direct`。仅在该工具已存在、权限允许、且已确认当前 `S` 和 `I` 时执行；无 MIID fallback 参数。首条同时输出 tags，若 tag 不唯一或 MID 不符即弃读。对每条必须核对 `TAGS status=0`、`DSP_QUERY status=0 error=0`、MIID、长度和值；**退出码 0 本身不代表 GET 成功**。

```sh
p=/data/local/tmp/sheng-ui.OESscb/read-direct
# S=当前 AGM session；I=当前 speaker AIF；上次 125/31 仅作日志比对
if [ -x "$p" ] && [ -n "$S" ] && [ -n "$I" ]; then
  for q in '0x08001024 16 0xc0000039' '0x08001024 16 0xc000003d' '0x08001017 12 0xc0000004' '0x0800101b 28 0xc0000004' '0x0800106a 4 0xc0000004' '0x1000a109 4 0xc0001003'; do
    LD_LIBRARY_PATH=/vendor/lib64 "$p" "$S" "$I" $q
  done
fi
```

四声道 MFC 的 16 字节按小端 `I6H` 解 rate/width/count/4 个 channel ID；TDM 的 28 字节按 `IIHHI6H` 解，其中下标 4/5/6 为 mask/frame slots/slot width。AGM GET 不支持、权限拒绝、姿态/播放中途切换均记未知；不要运行带 SET 的 `ShengSpeakerFormatProbe` 或 `ShengSpeakerMatrixProbe`。即使取得以上所有值，**仍需同一图中实际加载的 MiSound5 资源和输出标签/重排证据**，或能标识四个内部输出并独立观察端点的逐通道记录。双声道音乐、整体麦克风 PCM、六个 enable 开关都不能独立确认四个内部索引的映射。

## 离线复跑

```sh
cd /root/sheng-pixelos/android/device/xiaomi/sheng/interfaces/compat/harman/verification
python3 -B -m unittest -v test_speaker_route
set -o pipefail; python3 -B speaker_route.py | cmp - speaker-route.json
```

依赖 Python 3、`dtc` 和 JSON 中列出的本地文件；不需要 ADB。首次解析发现官方同型号的第三个 DTBO 条目没有六颗节点；已按上述边界显式区分，而不是忽略解析失败。五项测试覆盖固定产物、空功放读数、重复端点、policy 跨窗口错配和 standby 排除。
