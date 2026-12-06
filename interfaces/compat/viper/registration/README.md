# sheng Cure 注册与产品入口

`cure.xml` 给 `audio_effects_conf` 增加一个库和一个按 UUID 创建的 insert。完整源表为设备树 `configs/audio/sku_kalama/audio_effects.xml`。合并器接受已含相同声明的输入，遇到重复、冲突或自动挂载 Cure 时退出。输出路径须为新文件。设备产品继承 `device/xiaomi/sheng/interfaces/compat/viper/cure-product.mk`。

| 分区 | 产品路径 |
| --- | --- |
| vendor | `/vendor/etc/audio_effects.xml` 和 `/vendor/etc/audio/sku_kalama/audio_effects.xml`，同一份完整表 |
| odm | `/odm/lib64/soundfx/libsheng_viper_cure.so`，模块 `libsheng_viper_cure` |

库和 effect 的 XML 名称均为 `sheng_viper_cure`。Cure UUID `1cb8702a-68e8-4e11-9f0a-5d0c08f9a5b7`；外放 UUID `90380da3-8536-4744-a6a3-5731970e640f`。两者由独立库提供。只读父镜像增量组包时，将两处完整 XML 的目标 hash 以及新 ODM ELF 的精确 hash 加入对应分区输入，保留未改声明。若生成器维护 ODM 文件清单，在 `/lib64/soundfx/` 增加该 ELF，沿用相邻产品库的 uid/gid 0、0644、`u:object_r:vendor_file:s0`。Java 端点协议见 `../headphones/README.md`。

在 Android 源码根，WSL root 下运行下列工厂测试；最后两个参数分别为完整注册表和 `headphones/product_replay.py` 生成的已验证 ELF。脚本在独立临时根下启动非特权 QEMU Android 进程。两份 XML 分别过产品 XSD。产品 `libeffects.so` 从通用路径读取注册表，依次在 Cure 文件缺失、就位两种状态下枚举并创建实例。测试仅装入目标 ViPER 库，显式提供 Android 链接库搜索路径。完整系统 linker namespace、SELinux 和按 SKU 属性选表属于装机验证范围。

```sh
v=device/xiaomi/sheng/interfaces/compat/viper
python3 -B "$v/registration/replay_factory.py" \
    out-sheng-viper-only-20261206/validated-module.0qIMNZ \
    /tmp/sheng-viper-readback.936QJ5 \
    out-sheng-pixel-final-20261205-r2/target/product/sheng \
    device/xiaomi/sheng/configs/audio/sku_kalama/audio_effects.xml "$cure_so"
```
