# 10S 外放场景查表适配

`python3 forte_scene.py Forte_acdb_cal.acdb candidate.acdb` 从 sheng OS3.0.303.0.WNXCNXM 的 `/odm/etc/acdbdata/Forte/Forte_acdb_cal.acdb` 生成独立离线候选。脚本校验输入 SHA-256，输出路径必须是新文件。设备构建没有引用此候选。

10S V12.0.3.0.RGACNDM 的哈曼关闭动作发送场景 6，开启恢复先前场景。适配保留 sheng 的 MID `0x1000a100`、MIID `0x43b1`，对外放图 `0xb0000008` 的 tag `0xc0001003` 增加 `0xe3000000 = 6` 的查表行。其结果为 PID `0x1000a109`、4 字节小端整数 6。原 0–3 行及其他图引用的表保持原值。

场景查表以后的资源解析仍需验证。10S MiSound4 的 `/vendor/lib/rfsa/adsp/misound_res_spk.bin` 有 `HMBU`，包含 `AMP0` 和 `MMS0`。其中 MMS0 的两个索引使用 22.0，sheng MiSound5 的 4ch NORM 使用四个索引。sheng ODM 已提取的五个外放资源均缺少 HMBU，固件对 HMBU 名称的引用无法证明四通道处理合同。只有正确匹配的模块资源及四通道响应得到核验后才能验收原厂关闭音色。

10S 的 `HMBU` 组头位于 `0xfa0c`，组体自 `0xfa14` 起长 108 字节（含 `ENDM`），SHA-256 为 `f511aeeeb541f7968a7730a1ff4a744167e57e6e438b677cf2aa8d889f36faab`。可用 E 盘 `reports/harman-qdsp-diff-20261206/forte-mapping.py` 在各自含有 `Forte_acdb_cal.acdb` 的目录运行，对比输出前七列（图、模块、实例、selector、PID、长度和 payload）。
