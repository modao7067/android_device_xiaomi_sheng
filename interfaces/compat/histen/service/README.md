# sheng Histen 服务

`sheng-histend` 在 Android init 下以 nobody 身份运行。init 创建 `/dev/socket/sheng_histen`，模式为 0600，属主为 audioserver。sheng 的 vendor Audio HAL 承载 effects factory，由 `hal_audio_default` 连接。每个连接有独立的 `sheng-histen-worker` 和 musl `render --stream`，最多同时运行四个 worker。连接的两端传输 48 kHz、交错双声道、小端 float32，首个 240 帧块可在 EOF 前读回。客户端须边送边读，尾部用 `shutdown(SHUT_WR)` 收尾。

`runtime/` 是产品的直接输入。`Android.bp` 显式列出本版全部文件，Soong 将原始字节安装到 `/vendor/bin/sheng-histen`。`../stock.sha256` 固定 32 个原始输入，`render.sha256` 固定适配器。正常产品构建直接读源码树。校验或重建时在本目录运行以下命令。重建工具为 Python 3、GNU AArch64 GCC 和 binutils。

```sh
(cd runtime && sha256sum -c ../../stock.sha256 && sha256sum -c ../render.sha256)
python3 prepare-runtime.py --bundle runtime --output /path/to/new-runtime
python3 prepare-runtime.py --images /path/to/extractions --payload /path/to/captured/payload.bin --output /path/to/another-new-runtime
```

`image-paths.txt` 列出 Huawei 只读 `systemimg`、`sys_prod` 提取物中的 31 个路径。`payload.bin` 是前序原厂扬声器 `SCENE_MUSIC` SET_PARAM 的 96 字节抓取，已随本目录固化。复建渲染器使用 `../start.S`、`../histen_replay.c`、`../config_file_compat.c` 和 `../build.sh`，解释器由 `PT_INTERP` 直接进入。原厂 21 个库及 loader 保留原始字节。

## shell 临时测试

将独立测试归档解到 shell 可执行的私有目录，以 Android shell UID 2000 启动。示例选择新的 abstract 地址，退出服务时内核释放名字。

```sh
cd "$bundle"
sha256sum -c SHA256SUMS && sha256sum -c TEST-SHA256SUMS
./sheng-histend --socket @sheng.histen.test.12345 --bundle "$PWD"
```

客户端传 `sun_path[0] = '\0'`，紧接 `sheng.histen.test.12345` 字节，`addrlen = offsetof(struct sockaddr_un,sun_path) + 1 + 名称字节数`。调用方在发送 PCM 前用 `SO_PEERCRED` 核对服务端 UID 2000，服务端在 fork 前核对客户端 UID 2000。双方均沿用调用者的 SELinux 域，abstract 名不是凭据。Linux 主机也可用 `--socket /private/path` 手动监听，重名时 bind 失败。量产 rc 只调用无参入口，由 init 传 fd。
