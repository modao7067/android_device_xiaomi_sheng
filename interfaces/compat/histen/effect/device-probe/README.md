# Histen 服务和回调节拍验收

`bash build.sh` 在上级 effect 目录的全新 `out.*` 下构建 Android arm64 shell 探针。探针通过调用方指定的插件启动一个独立 AELI 实例，使用内置扬声器路由、双声道 float、48 kHz、相同输入输出地址及确定性的非静音 PCM。每个回调为一整批，按单调时钟绝对时间调度，实时采集完成后再输出 CSV。DISABLE 后按相同节拍排空，释放实例。全局 AudioFlinger 实例和物理输出不参与这次测量。

构建时指定 `HISTEN_ANDROID_SYSTEM` 和 `HISTEN_CRTBEGIN`，与上级外放回放脚本使用相同输入。在可加载指定插件和其同目录 direct 库的环境中使用；仅当验证服务回退时才需可访问服务 socket。第一个参数是该环境下可见的插件绝对路径。例子使用 1920 帧、20 秒。

```sh
./histen-cadence-probe /odm/lib64/soundfx/libsheng_histen_speaker_effect.so 1920 20 > histen-1920.csv
```

其它支持的帧数为 960、240，持续时间为 2 至 600 秒。探针不会启动服务、安装插件或更改路由配置。建议各节拍依次运行。

CSV 每行给出回调序号、帧数、距目标时刻的启动迟到纳秒数、process 用时、key 0 和 key 1。stderr 给出汇总。退出码 0 要求全程无回调完成超期，且从第 1 秒起每次回调就绪并新增 `frame_count / 240` 个 wet 块。退出码 1 表示有完整测量但未达此条件；退出码 2 表示参数、加载或接口错误。持续测试第 1 秒内的冷启动也记录在 CSV。服务不可达、超负载或当前测试域权限不足时，读数可能持续为干声；具体原因需结合服务日志定位。
