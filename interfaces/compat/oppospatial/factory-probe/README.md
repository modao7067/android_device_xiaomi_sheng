# 查询已注册的 Spatializer

从 sheng 的 Android 源码树运行 `bash interfaces/compat/oppospatial/factory-probe/build.sh`（工作目录为设备树）。脚本在新的 `out.*` 目录编译 ARM64 可执行文件并打印路径。将 `query` 放入本机型 userdebug 设备的临时目录，以具备访问音频 HIDL 服务权限的身份执行。

程序按 HIDL 7.0 工厂枚举顺序列出标准 spatializer type 下的实现 UUID，并在 output-stage / IO_NONE 上逐个创建短时实例。它读取头部跟踪能力、等级、模式、输入掩码与可选的已空间化掩码，然后关闭实例。输出保留原始小端参数字节和 HAL 返回值。可选字段缺失时继续报告；必需的查询失败、响应形状不符、工厂不存在或匹配数为零时退出非零。整个查询没有 enable 或音频输出操作。播放路由和实际处理帧须在选定引擎的媒体会话中另行验证。
