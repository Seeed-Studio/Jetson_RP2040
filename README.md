# Jetson_RP2040

RP2040 电源管理固件，适用于 Seeed reServer Industrial J401。V1.6 在 V1.5 启动逻辑的基础上增加 I²C 状态查询和签名 A/B 升级。

- [下载固件](https://github.com/Seeed-Studio/Jetson_RP2040/releases)
- [English SOP](docs/SOP_EN.md) | [中文操作指南](docs/SOP.md)

**RP2040 控制 Jetson 供电。** 首次烧录或复位 RP2040 前必须让 Jetson 安全停机。已运行 V1.6 的设备请优先使用匹配的签名 `.ota` 包，完整 UF2 会重置分区状态。
