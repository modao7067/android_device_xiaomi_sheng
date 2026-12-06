# sheng 哈曼链路现场采集

每次只测一个真实媒体端点。先约好平板窗口，停止其他播放器、通话及投屏，将媒体路由切到要测的端点，将该端点的媒体音量设为 **1/25（最低可听档）**。Android shell 命令为 `cmd audio set-volume 3 1`。探针在启动时和采样期间核对音量为 1、上限为 25，且媒体未静音。

## 运行

在能通过既有授权 ADB 访问该平板的 Bash 中执行。`ADB` 可指向已有客户端的绝对路径。`SERIAL` 取本机实际授权序列号。默认包名专供诊断。本次交付沿用上版探针签名，可用 `install -r` 原位更新。

```bash
cd /root/sheng-pixelos/android/device/xiaomi/sheng/interfaces/compat/harman/route-probe
job=/root/sheng-pixelos/diagnostics/usb3-kbuild.hVvpC4HQ/harman-headphone
apk="$job/route-1of25.gYHnOY60/probe/ShengRouteProbe.apk"
: "${SERIAL:?先设置已授权的平板序列号}"
"${ADB:-adb}" -s "$SERIAL" install -r "$apk"
run=$(mktemp -d "$job/live.XXXXXXXX")
"${ADB:-adb}" -s "$SERIAL" shell cmd audio set-volume 3 1
./capture.sh "$SERIAL" speaker "$run/speaker"
```

外放完成后，连接一副已知 USB 耳机，暂停其他媒体，重新将**耳机端点**的媒体音量设为 1/25，再运行 `./capture.sh "$SERIAL" usb "$run/usb"`。A2DP 耳机用 `a2dp` 单独采集；同时记下耳机型号、活动端点及协商编解码器。`wired` 接受系统识别为模拟有线耳机或耳麦的端口。`usb` 只接受 `TYPE_USB_HEADSET`；若设备枚举成普通 USB DAC，保留拒绝记录。蓝牙音箱也能报告 A2DP，端点类别须单独核对。保留整个 `$run`。

探针仅建立一条 48 kHz 双声道媒体轨，固定缓冲含峰值约 −60 dBFS 的 500 Hz PCM，开始时本轨增益为零。读到唯一匹配的路由后才放开本轨增益。每 250 ms 核对系统媒体音量和端口；音量或端点变化、离开前台会中止并释放播放轨。正常约 12 秒结束，即使主机断连，PCM 最多 14 秒。按返回可提前结束。设备的路由、媒体音量、Forte 文件和音效参数均不写入。脚本退出时停止专用探针；所有端点测完后移除本次安装的 APK：

```bash
"${ADB:-adb}" -s "$SERIAL" uninstall org.lineageos.sheng.harmanprobe
```

重新构建可运行 `./build.sh /绝对路径/新的输出目录`。该 APK 使用新生成的独立诊断签名。

## 如何判读

1. `probe.log` 应有唯一端口、同一 session、持续增长的 frame 和 `DONE`。以两份 flinger 的 UID、session、活动轨和帧增长，对照 policy 同窗口的实际输出。探针中的 `port` 来自 `AudioDeviceInfo.getId()`，是设备端口；AF 的 track port 与 policy 客户端匹配，两种端口编号分开核验。
2. 在 `window.log` 找到这段播放对应的 AGM connect/disconnect。AF session 与 AGM session 使用不同的编号。只有在端点和时间窗口唯一时，才登记活动的 AGM session/AIF。缺日志、镜像、多活动流或仅看到 standby 的窗口，记为证据不足。`DONE` 只说明探针观察到路由与帧推进。
3. 在**已有授权的厂商只读诊断入口**，同窗枚举 `0xc0001003` 的实际 MID/MIID，再按该实例查四字节场景 PID `0x1000a109`，保存返回码、大小和值。外放预期 MID `0x1000a100`，耳机 `0x1000a102`。历史外放读数和静态实例号不能替代现场枚举。若无授权读口或出现 AVC，保留原始错误，该次只验到框架路由。若要确认使用了哪份 HMBU，还须同图的资源加载身份和可复原输出对照。
4. `verification/pal_scene.py` （位于上一级目录）输入原厂 ODM `etc`，解析默认 deep-buffer RX 实例 1 的 PAL stream/device/devicepp，沿 Forte GKVT/GKVL/POOL 到子图，再按场景标签、实例、定义与 POOL 查实际 payload。A2DP 用 LDAC 配置。现场只有在完整键向量一致时才能对照此结果。`forte_scene.py --graph` 可在新文件中对单个子图试生成 selector 6。10S 的场景 6 属于原厂关闭操作；这些离线候选不安装到平板。
