# c17 扬声器 Spatializer 的控制参数

`scan.py` 对固定版本的原厂 ELF、APK、服务 JAR 和配置做静态取证。目标是查明谁产生参数、传入什么值。输出含原厂输入 SHA-256、ELF 虚拟地址、DEX 成员及成员内字节偏移、配置行号和动态重定位。针对参数的解释见工作区 `reports/oppo-spatial-controls-c17-20261207/结论.md`。

在 WSL 私有 mount namespace 内使用以下命令。`ROOT` 指向挂载目录的共同父目录，其下需有 `system/system`、`system_ext`、`odm`、`my_product`。仅缺 system 时，从 c17 `payload.bin` 用 `ota_extractor --partitions=system` 提取到专用 tmpfs 目录。该镜像占 1,048,915,968 字节，同时需给单个 DEX 临时文件留出空间。使用前查看 `df -h /dev/shm`。其余三份镜像可直接复用 E 盘 `reports/oppo-oreality-20261206-0743` 的只读输入。分别用 `blkid -p` 确认类型，EROFS 使用 `loop,ro,nodev,nosuid,noexec`，ext4 再加 `noload`。

```bash
HOST=/root/sheng-pixelos/android/out-sheng-pixel-final-20261205-r2/host/linux-x86/bin
TMPDIR="$SCRATCH" python3 -B scan.py "$ROOT" "$REPORT/evidence.json" --dexdump "$HOST/dexdump"
```

`SCRATCH` 为专用可写临时目录。依赖 `nm`、`c++filt`、`llvm-readelf`、`aarch64-linux-gnu-objdump` 和 Android `dexdump`。对照同名但不同 SHA 的库会停止，避免把 c17 的偏移用于其他版本。工具仅读取挂载目录，并写入指定的结果文件和临时 DEX。可改用另一个结果文件名复跑，然后用 `cmp` 核对。

`evidence.json` 中 `native` 的分支指令保留地址。用 `.rela.plt` 对照实际跳板的 GOT 槽，例如扩展库 `0x9c128 → 0xd1258 → GOT 0xda550 → EffectModule::setMaxChannelCount`。GNU objdump 在此 BTI 布局中会将附近其他 PLT 名称标在指令后，工具剔除了那些注释。DEX 以类和方法标识调用，原厂代码均未执行或修改。
