# sheng 原厂 MiSound5 外放查表回放

`stock_replay.py` 针对 sheng OS3.0.303.0.WNXCNXM 和 thyme V12.0.3.0.RGACNDM。它校验 sheng `adsp.b42`、五份 sheng 外放资源和一份 thyme 外放资源的 SHA-256，解析资源中的模型与场景，并用 QEMU 执行 sheng 原厂 Hexagon 查表指令。

- 在选择器标志为零、场景键为 1、2、20 的测试表中，输入 1、2、6、99 分别得到 `NORM`、`MOVI`、`HMBU`、`NORM`。这项检查覆盖场景名称查表。
- 四个逻辑槽各自测试模型键 0、10、20、21、22。测试表以非零标记代替模型指针，模型缺失时返回零。小数输入 10.9 截断到键 10。
- 模型槽为空或缺少所请求采样率时，原指令走诊断 `0x31` 分支。模型具有 48 kHz 条目时进入读取分支。活动 SOS 和 PCM 的测量方法见[四通道回放](SHENG-MMS5-4CH.md)。

在本目录运行以下命令。`STOCK_ROOT` 指向包含 `sheng/pil`、`sheng/odm` 和 `thyme/lib` 的原厂输入目录。依赖 Python 3、`llvm-mc-20`、`ld.lld-20` 和 `qemu-hexagon`。生成的汇编、目标文件和可执行文件使用系统临时目录。

```bash
set -o pipefail
python3 -B stock_replay.py "${STOCK_ROOT:?}" | cmp - stock-replay.json
```
