# sheng HIDL 7.1 primary 单周期开流探针

在本目录执行 `bash build.sh`。脚本使用 sheng R2 的生成头文件、CRT、vendor/system 库和树内 clang，在新建的 `out.XXXXXXXX/` 生成 arm64 PIE `sheng-spatial-open`。可移植到同一产品的私有测试目录。它不需要安装为系统模块。现成 `tinyplay` 无法指定这组 HIDL 属性；调用契约参考同树 `AudioPrimaryHidlHalTest.h` 的开流测试及 `StreamOut.cpp` 的写队列。

## 调用

由持有测试窗口的一方在内置扬声器已选、媒体空闲、无通话及外接音频活动时选用一个模式。保留前后的音频策略、活动输出与音效选择快照。执行上下文须能加载匹配的 vendor HIDL 库、查询 AudioFlinger 及访问默认 audio HAL；加载或授权失败时保留原始错误。

```sh
LD_LIBRARY_PATH=/vendor/lib64 ./sheng-spatial-open --open-only
```

以 AudioFlinger 的 `newAudioUniqueId(OUTPUT)` 分配本次 IO，在远端 `IDevicesFactory/default` 打开 `primary`。向 `openOutputStream_7_1` 传入内置扬声器、空地址、单个 `SPATIALIZER` flag、48 kHz PCM16 stereo 和 gain=0 的 MEDIA/MUSIC 元数据。读取实际音频属性与 buffer 大小，随后关闭自己的流和设备包装。

```sh
LD_LIBRARY_PATH=/vendor/lib64 ./sheng-spatial-open --silent-period
```

相同开流和属性检查通过后，以 FMQ 写一个 480 帧周期，左右声道全部为数字零，共 1920 字节。记录 writer TID、FMQ 状态和 HAL 回报字节数，执行 standby 和两次 close。FMQ 等待限时两秒；Binder 调用由服务响应。无参数或错参返回 64，获取 IO 失败返回 1，工厂不可用返回 2，设备打开失败返回 3，流阶段或清理失败返回 4。返回 0 表示所选模式的接口检查通过。

## 判读

在同一次捕获内，以 `hal_writer_tid` 对齐 `AHAL: AudioStream: Open` 的类型和格式、AGM `graph_start` 返回值、PAL `pal_stream_start` 返回值。预期 `PAL_STREAM_SPATIAL_AUDIO=27`。如失败，保存 `Pal Stream Open Error (%x)` 的原始十六进制、`failed to start stream. ret=` 的原始返回值以及 HIDL `Result`。PCM 错误恢复路径 `onWriteError()` 可能回报完整字节数；缺少同窗 PAL 证据时，启动状态仍待核实。关闭阶段以 standby、graph stop/close、前端释放和 PAL close 对照。此探针绕过 APM，直接验证 HAL；输出级效果实例和声学结果要另取证。

探针不设置系统音量、不请求策略路由切换。直接打开 primary 仍会更新 HAL source metadata，并可能通知 GEF；厂商 `adev_open` 可增加单例引用，`adev_close` 未对称递减。仅作一次性验证，不循环运行。保留现场快照用于核对共享状态，尤其是并发播放和蓝牙路由。
