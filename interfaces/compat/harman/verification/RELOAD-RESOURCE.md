# sheng 外放播放会话、资源选择与 reload

原厂 OS3 的触发键是 `misound_res_update`。固定固件支持用 `GET 0x1000a127` 读出资源选择状态。Pixel 历史外放会话已暴露相应 tag；首次只读快照的外放线程均处于 standby。随后在独占外放窗口关联了同一实际媒体轨，设备 shell 的探针未能加载 AGM 库，活动文件身份仍待验证。

## 原厂控制链

从保存的 `sheng-os3-sound/vendor_a.img` 私有命名空间只读提取两份 AArch64 ELF。以下地址是各 ELF 的 VA。primary SHA-256 为 `cc212fb0becc34adc839866cb609407de3d47dc8538f8cbf577913708db4e0a5`，PAL 为 `01aa46fc8b3099e1a52730ec7ac3de13e9037f54af8bd371d5ab7db7b3048718`。

| 环节 | 可复核的行为 |
|---|---|
| `audio.primary.kalama.so` | `AudioDeviceCustom::SetParameters` 在 `0xce01c–0xce048` 以 `str_parms_get_str` 取 `misound_res_update`。取得非空值就把单字节设为 1，`0xce088–0xce094` 调 `pal_set_param(0xff000005, &flag, 1)`。该分支只检查长度，并未把 `false` 解析成关闭请求。 |
| `libar-pal.so` | `ResourceManager::setParameter` 在 `0x3ff858–0x3ff87c` 保存全局更新字节（偏移 `0x4c9`），长度为 1 时调 `handleStreamMisoundStateChange`。后者遍历流，`0x403bb8` 起用掩码 `0x4000c` 筛选类型 2、3、18，即 deep buffer、compressed、PCM offload，在 `0x403c08` 经流虚表分发 `0xff000005`。 |
| 已定位的流实现 | `StreamCompress::setParameters` 在 `0x2ddcf8–0x2ddd34` 构造 tag `0xc0001018`、key `0xfc000000` 并调 `send_tkv_payload`。`StreamCompress::start` 在 `0x2da78c–0x2da810` 检查类型和之前保存的更新字节，条件命中时发送同一 tag/key，成功后 `0x2dab38` 清该字节。这里直接解码的是 `StreamCompress` 的发送分支；其他流类型各自的虚目标仍需分别确认。 |
| Forte 外放子图 | 基于原始表 `TMLU/TMDE`、`MTKL`、`MTKT/MTLU/MTDE/MTDO/POOL`，`0xb0000008` 的这个 tag 映射 MID `0x1000a100`、MIID `0x43b1`；selector 0、1 各下发 `PID 0x1000a127`、4 字节小端 0、1。`CSLU/CDLU/CDDE/CDDO` 的无键默认值为 0。该控制独立于场景 tag `0xc0001003`。 |
| Hexagon CAPI | 原 SET 分发表 `0xb088a90c` 对该 PID 指向 `0xb048ee1c`，值 1 把 `0xb15fa68c` 置 10。原 GET 分发表 `0xb088a9ac` 指向 `0xb048f304`，读回同一全局变量。属性重新协商后，DSP 探测 data 路径并按原逻辑选择或复用资源。单次 HAL 参数调用能否令一个已经播放的 Pixel 流重交 `0x10008`，目前没有运行记录。 |

原厂二进制中还存在 `misound_res_spk_power_*.bin`，路径出现在 primary HAL 的功耗处理上下文。MiSound5 扬声器 CAPI 的两个内置路径均以 `misound_res_spk.bin` 结尾。定向检索保存的系统扩展/产品 MiSound、MIUI 音频相关框架、PowerKeeper 等 DEX、对应可得的 VDEX，以及 vendor/ODM init 配置，未定位负责把 `misound_res_spk4ch.bin` 装入 data 路径的上层调用点。厂包包括创建 `/data/vendor/audio` 的 init 规则。创建目录本身无法说明后续写入者或文件内容。

Pixel r2 产品 `audio.primary.kalama.so`、`libar-pal.so` 的 Build ID 分别为 `8e9695396f6adde29ce9b5cbab840a5e` 和 `0dba84625f549f185263f4bfdd2aee43`，有别于原厂 `dde07558cfe336722627add99e9e7e40` 和 `5d19f21d80784744e7a479d565586e57`。r2 ELF 未见以上命名更新键/处理函数字符串。设备树的 `audio.primary.sheng` 将 parameter 请求转交 kalama，额外处理旋转。仅凭 Forte 一致，不能推出 Pixel 用户态实现了原厂 reload。当前 A 槽实机 shell 对这些 vendor ELF 的读取被拒，r2 对照仅代表对应的本地产品。

## 原 CAPI GET 和真实路径分支回放

`reload_resource.py` 使用上一项回放的固定 ADSP 和运行环境。在 48 kHz 四路合法输入格式下，用 **ODM 基础文件**（13,648 字节）提供 ODM 路径；data 路径存在时供应 **原厂 4ch 文件**（71,952 字节）。只替代宿主文件服务。只有路径字符串完全相符才允许打开；对整文件读取检查长度、起点和实际读取次数。无复制到设备。原 CAPI GET 调用前预填 `0xdeadbeef`，长度字段设为 `actual=0, max=4`。

| 操作 | GET 状态值 | data / ODM 累计整文件读取 |
|---|---:|---:|
| 未建图 | 0 | 0 / 0 |
| data 缺失，第一次建图 | 2 | 0 / 1 |
| data 出现，重交同一格式 | 2 | 0 / 1 |
| SET 0，再 GET | 2 | 0 / 1 |
| SET 1，尚未重交格式 | 10 | 0 / 1 |
| 重交格式，data 命中 | 1 | 1 / 1 |
| 隐去 data，SET 1 | 10 | 1 / 1 |
| 重交格式，回 ODM | 2 | 1 / 1 |

最后一步再次尝试打开 data，随后使用先前已缓存的 ODM 内容。这里 **2 表示选中 ODM 路径，不能当成重新从 ODM 读盘的证明**。1 同样只标记 data，无法分辨该文件是 4ch、基础版或其他覆盖内容。原 GET 在所有观测点返回成功并写入 4 字节值，却保留传入的 `actual_data_len=0`。因此读到空 payload 的传输层须标记为无有效结果。状态在 DSP 全局共享，其他会话可改变它。

## 首次只读快照与查询方法

单设备 `ca10ede3`，A 槽，指纹 `Xiaomi/custom_sheng/sheng:17/CP2A.260605.016/eng.root:userdebug/test-keys`。AudioFlinger 设备本地 `00:58:12`、`01:05:49` 两个窗口，当前外放线程均 standby；后一窗口日志里最近的 AGM 125/AIF 31 已 disconnect。对现存 logcat 去除 adbd 回显后，没有能识别本次 MiSound 资源选择的打开记录。shell 能读取 ODM 的基础、4ch、三个 power 文件与 Forte，其 SHA-256 均与已保存的厂包一致；读取 `/data/vendor/audio`、RPC 进程 fd 及相关 vendor ELF 时遭拒，环境没有可用的 `su`。全程没有启动播放、发 SET 或改变挂载。

既有 `harman-qdsp-diff-20261206/live-110321/paired.log` 的 AF 97609 / AGM 125 / speaker AIF 31 在活动外放探针播放时三次枚举到 `TAG=c0001018 MID=1000a100 MIID=000043b1`。同场读回 enable=1、scene=1；该记录未查询 A127。该历史音轨使用零 PCM。文件存在、曾枚举 tag、历史 scene=1，三项都不能确定实际媒体使用了哪个文件。

核验窗口使用正常外放媒体播放，保持现有挂载。先用同窗口 AF、policy 与 AGM connect 确认唯一活动的 speaker session/AIF；同时开始采集 `audioadsprpcd`/FastRPC 的文件打开和读盘记录。设备上已有的 `read-direct` 本次核对 SHA-256 为 `f4c848687939c5f12ffc398a014dc0f4f9f8717d003095b68d883d0740183ce2`。下列是 Android shell 中的只读查询；`S`、`I` 需取当次的标识，不提供历史 MIID fallback。

```sh
p=/data/local/tmp/sheng-ui.OESscb/read-direct
LD_LIBRARY_PATH=/vendor/lib64 "$p" "${S:?AGM session}" "${I:?speaker AIF}" 0x1000a101 4 0xc0001001
LD_LIBRARY_PATH=/vendor/lib64 "$p" "$S" "$I" 0x1000a127 4 0xc0001018
LD_LIBRARY_PATH=/vendor/lib64 "$p" "$S" "$I" 0x1000a109 4 0xc0001003
LD_LIBRARY_PATH=/vendor/lib64 "$p" "$S" "$I" 0x1000a127 4 0xc0001018
```

核对 tag 唯一且 MID/MIID 与外放实例匹配，GET 的 `status=0 error=0 bytes=4` 且两次路径状态稳定，前后 AF 仍是同一活动轨。若只有零值或无回包，需结合 CAPI 实际长度行为判读；若只得到 1，仍需 RPC namespace 内目标文件身份或打开时字节证据。若无这些权限/日志，只报告路径状态。这个窗口不需要改临时挂载。

## 复跑和证据位置

```bash
cd /root/sheng-pixelos/android/device/xiaomi/sheng/interfaces/compat/harman/verification
set -o pipefail
ulimit -c 0
python3 -B reload_resource.py | cmp - reload-resource.json
```

诊断目录 `/root/sheng-pixelos/diagnostics/sheng-session-reload.CZmXY7` 保留 `primary.asm`、`pal.asm`、`capi-get.asm`、两份 AF/policy 快照、`route-agm.txt`、`shell-files.txt` 和 `live-reader.txt`。JSON 保留 Forte 双行、8 次原始 GET 的 QEMU stdout 及输入哈希。

## 2026-12-07 普通播放器外放实测

Windows SDK `adb.exe` 指定唯一设备 `ca10ede3`。按 Bose 验收流程断开 REDMI Buds 8 Pro，用 `dev.sheng.regression.musicplayer/.PlayerActivity` 的「开始播放」启动真实 48 kHz 立体声媒体。外放前和查询窗口内均回读媒体音量 1/25。查询时的设备本地时间为 03:38:54.280 至 03:38:55.900。

- 播放器界面报告内置扬声器、设备端口 3；AF 前后均为非 standby 的 speaker 输出，I/O 21、track 67、PID/UID 23972/10209、session 18833、轨道端口 51。两次 policy 均列该 client 为 Active。AF `Server` 从 `0x54d80` 进到 `0x67980`，增加 76,800 帧。AGM session 117 已断开，目标窗口仅余 session 125 / AIF 31。
- 经已固定哈希的 `read-direct` 顺序查询 A101、A127、A109、A127。四次均在 `dlopen("libagmclient.so")` 返回错误，退出码 2，未进入 tag 枚举或 GET。已取得轨道归属；本次 enable、scene、两次路径状态和活动文件 SHA 均无读数。shell 对 vendor 库路径、data 覆盖文件和 RPC 进程 fd 的读取遭拒。筛选后的同期 logcat 有 AGM 连接/断开，无所需的 MiSound 文件打开记录。可读取的 ODM 候选哈希与离线输入相符。
- 停播后核对播放器已退出。首次回到音效页时服务报告等待就绪，后续观察到外放音量及音效页发生变化，原因未定。按设备详情页重新核对路由、音量和音效；最终 REDMI Buds 8 Pro 为活动 A2DP 输出，媒体 9/25、外放记忆 1/25，Huawei Histen 页显示「已开启」「常规」，电源状态 `Dozing`。本次仅做普通播放、用户态恢复和只读探针，无 DSP SET 或分区替换。

原始证据目录 `/root/sheng-pixelos/diagnostics/harman-live-reload.CYhT0l`。`take3/021-before-af.txt` 至 `032-end-log.txt` 包含前后 AF/policy、AGM、音量、文件访问结果和四次探针原文；`take3/commands.log` 保留命令、顺序及退出码。`finish/009-effect-page.txt`、`011-final.txt`、`012-diagnostic-access.txt` 分别保留最终 Histen 界面、音量/路由/熄屏状态及播放器退出证据。`reload-live.json` 记录实际读取字段、空结果与关键原始文件 SHA-256。复核资源状态仍需要能正常加载 AGM 的只读诊断环境和同窗口文件证据。
