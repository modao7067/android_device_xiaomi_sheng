# sheng 哈曼音乐场景

ShengDolby 用 MiSound 参数 15 选择音乐场景 7，退出时恢复保存的场景。扬声器支持 speaker7 Forte 和增加耳机场景的双路 Forte。耳机使用双路 Forte 与配套耳机资源，应用校验完整 SHA-256，并核对当前媒体 A2DP 耳机地址和实际协商的 AAC 或 SBC。资源与场景生成逻辑见[扬声器音乐资源](verification/speaker_music_bank.py)、[耳机音乐资源](verification/headphone_music_bank.py)和[耳机 Forte](verification/headphone_music_forte.py)。

## 原厂场景 6 的离线对照

`python3 forte_scene.py Forte_acdb_cal.acdb candidate.acdb` 从 sheng OS3.0.303.0.WNXCNXM 原厂 Forte 生成独立的外放查表试件。脚本校验输入 SHA-256，输出路径必须是新文件。它在图 `0xb0000008`、tag `0xc0001003` 上增加 `0xe3000000 = 6`，使用 MID `0x1000a100`、MIID `0x43b1`、PID `0x1000a109` 和四字节小端值 6。

10S 的哈曼关闭动作发送场景 6，开启时恢复先前场景。其外放 `HMBU` 组头位于 `+0xfa0c`，组体含 `AMP0` 和 `MMS0`。两个 MMS0 索引写入 `22.0`。原厂 sheng 四通道 `NORM` 使用四个索引。模型查表、活动滤波器及耳机自动场景恢复各有独立的回放记录。[外放查表](verification/REPORT.md) · [10S 模型键 22](verification/THYME-MMS22.md) · [耳机场景恢复](verification/headphone-music-cycle/receipt.json)
